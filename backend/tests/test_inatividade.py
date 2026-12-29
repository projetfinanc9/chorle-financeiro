from datetime import datetime, timedelta, timezone
from unittest import TestCase
from unittest.mock import patch, MagicMock
from fastapi import HTTPException, Response
from pydantic import ValidationError

import inatividade as timer
import laura_atendimento as caixa
import zenvia_chatbot as bot
from acessos import areas, CAIXA


class Inatividade(TestCase):
    def setUp(self):
        self.agora = datetime.now(timezone.utc)
        self.cfg = dict(ativo=True,manual=True,aviso=15,espera=5,
                        alterado_em=(self.agora-timedelta(days=2)).isoformat())
        self.chat = dict(status="laura", assistente="Flor", mensagens=[], empresa=12,
                         remetente="canal",telefone="cliente", ultima_entrada=self.agora.isoformat())
        self.estado = dict(atendimento=self.chat,segunda_via={"etapa":"cpf"})
        self.linha = dict(id="sessao",revisao=4,estado=self.estado)
        timer.armar(self.estado,self.agora)
        self.supa = self.enterContext(patch.object(timer,"supa",return_value=[{"id":"sessao"}]))
        self.envio = self.enterContext(patch.object(bot,"responder",return_value=True))
        self.canal = self.enterContext(patch.object(bot,"configuracao",return_value={"empresa":12}))
        self.bloqueio = self.enterContext(patch("bloqueios.restrito",return_value=False))

    def test_pedido_cliente(self):
        self.chat.update(status="em_atendimento",responsavel="operador")
        with patch.object(timer,"configuracao",return_value=self.cfg):
            novo=caixa.tratar_conversa({"atendimento":self.chat},"canal","cliente","evento",
                "Ok, pode finalizar esse atendimento.",{"empresa":12})
        self.assertEqual(novo["atendimento"]["status"],"encerrada")
        self.assertEqual(self.chat["encerrado_por"],"cliente")
        self.assertEqual(len(self.chat["mensagens"]),2)
        self.envio.assert_called_once()

    def test_nao_encerrar_por_engano(self):
        for frase in ("ok","obrigada","não pode finalizar","pode encerrar?",
                      "pode fechar","pode fechar o acordo","pode encerrar, mas falta o boleto"):
            self.assertFalse(caixa.pedido_encerramento(frase),frase)
        for frase in ("Pode encerrar, obrigado!", "finalizar", "Feche o chamado por favor"):
            self.assertTrue(caixa.pedido_encerramento(frase),frase)

    def processar(self,minutos):
        timer.processar(self.linha,self.cfg,self.agora+timedelta(minutes=minutos))

    def test_aviso_e_encerramento(self):
        self.processar(14)
        self.supa.assert_not_called()
        self.processar(15)
        mensagem=self.envio.call_args.args[-1]["text"]
        self.assertIn("Flor",mensagem)
        self.assertIn("5 minutos",mensagem)
        estado=self.supa.call_args.kwargs["json"]["estado"]
        self.assertIn("segunda_via",estado)
        self.assertEqual(estado["etapa_aviso"],"encerrar")
        self.linha.update(estado=estado,revisao=5)
        self.cfg["espera"]=1
        self.agora=datetime.fromisoformat(estado["desde_aviso"])
        self.processar(4)
        self.assertEqual(self.envio.call_count,1)
        self.processar(5)
        self.assertEqual(self.envio.call_count,2)
        self.assertEqual(self.chat["status"],"inativa")
        self.assertNotIn("segunda_via",self.supa.call_args.kwargs["json"]["estado"])
        self.assertEqual(areas(CAIXA,"inativa"),{"chatbot"})

    def test_reinicio(self):
        self.estado.update(etapa_aviso="encerrar",espera_aviso=5)
        timer.armar(self.estado,self.agora+timedelta(minutes=4))
        self.processar(18)
        self.envio.assert_not_called()
        self.assertEqual(self.estado["etapa_aviso"],"avisar")

    def test_fila_e_historico_protegidos(self):
        for status in ("aguardando","em_atendimento","encerrada","resolvida","inativa"):
            self.chat["status"]=status
            self.processar(60)
        self.supa.assert_not_called()

    def test_desligado(self):
        self.cfg["ativo"]=False
        self.processar(20)
        self.supa.assert_not_called()

    def test_reserva_perdida(self):
        self.supa.return_value=[]
        self.processar(15)
        self.envio.assert_not_called()

    def test_sem_autorizacao(self):
        self.canal.return_value=None
        self.processar(15)
        self.envio.assert_not_called()

    def test_janela_e_bloqueio(self):
        timer.notificar(self.chat,"manual",self.agora+timedelta(hours=24))
        self.bloqueio.return_value=True
        timer.notificar(self.chat,"manual",self.agora)
        self.envio.assert_not_called()

    def test_manual(self):
        self.supa.return_value=[self.cfg]
        self.cfg["manual"]=False
        timer.encerrar_manual(self.chat,self.agora)
        self.envio.assert_not_called()
        self.cfg["manual"]=True
        self.assertEqual(timer.encerrar_manual(self.chat,self.agora),"aceita")
        self.assertIn("Financeiro",self.chat["mensagens"][0]["texto"])

    def test_sem_confirmacao(self):
        self.envio.return_value=False
        self.processar(15)
        self.assertEqual(self.chat["mensagens"][0]["status"],"sem confirmação")

    def test_atendimento_desatualizado(self):
        self.chat.update(responsavel="teste",status="em_atendimento",chamado_id="a")
        req=MagicMock()
        req.state.perfil={"email":"teste"}
        with patch.object(caixa,"banco") as banco:
            banco().select().eq().limit().execute().data=[self.linha]
            with self.assertRaises(HTTPException) as erro:
                caixa.agir("sessao",caixa.Acao(tipo="encerrar",revisao=3,chamado_id="a"),Response(),req)
            self.assertEqual(erro.exception.status_code,409)
            self.envio.assert_not_called()

    def test_limites(self):
        with self.assertRaises(ValidationError):
            timer.Prazos(ativo=True,manual=True,aviso=0,espera=5)

    def test_entrada_durante_aviso(self):
        db=MagicMock()
        tabela=db.table()
        tabela.upsert().execute().data=[{}]
        ocupado=dict(self.linha,estado={"enviando_aviso":True},ocupado_ate=(self.agora+timedelta(seconds=10)).isoformat())
        tabela.select().eq().limit().execute().data=[dict(self.linha,ocupado_ate=self.agora.isoformat(),expira_em=self.agora.isoformat())]
        tabela.update().eq().eq().execute().data=[{}]
        with patch("time.sleep"),patch.dict("os.environ",LACA_LAURA_CAIXA_ATIVA="1"),patch.object(bot,"digest",return_value="msg"),patch.object(caixa,"tratar_conversa",return_value=self.estado) as tratar:
            bot.tratar(db,"id",ocupado,"canal","cliente","msg","oi",{"modo":"laura_multi"})
            tratar.assert_called_once()
