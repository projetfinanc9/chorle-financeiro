import os
from unittest import TestCase
from unittest.mock import MagicMock, patch
from uuid import uuid4
from datetime import datetime, timezone
from fastapi import BackgroundTasks
import requests
from fastapi import HTTPException
import audios as a
import laura_atendimento as laura
import zenvia_chatbot as bot
import zenvia_respostas as webhook
from acessos import areas, BASE

ARQUIVO = {"url":"https://media.zenvia.com/audio.ogg?assinatura=teste"}
DADOS = b"OggS"+bytes(300)


class Audios(TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ,dict(LACA_AUDIO_ATIVO="1", LACA_LAURA_SEGUNDA_VIA="1",
            LACA_CHATBOT_SEGREDO="x"*32,LACA_LAURA_OPENAI_KEY="teste",LACA_AUDIO_HOSTS="media.zenvia.com")))
        self.get = self.enterContext(patch.object(requests,"get"))
        self.arq = self.get.return_value.__enter__.return_value
        self.arq.headers={}
        self.arq.status_code=200
        self.arq.iter_content.return_value=[DADOS]
        self.post = self.enterContext(patch.object(requests,"post"))
        self.post.return_value.status_code=200
        self.post.return_value.json.return_value={"text":"Quero renegociar"}
        self.banco=self.enterContext(patch.object(a,"supa"))
        self.canal=dict(modo="laura_multi",empresa=7,empreendimento=53,centro=53,ia=False)
        self.enviar=self.enterContext(patch.object(bot,"responder",return_value=True))
        self.enterContext(patch.object(bot,"configuracao",return_value=self.canal))
        self.enterContext(patch("bloqueios.ativos",return_value=[]))

    def conversa(self,estado=None):
        return laura.tratar_conversa(estado or {},"559184095229","teste","evento","",self.canal,ARQUIVO)

    def test_ogg(self):
        self.assertEqual(a.localizar([{"type":"file","fileMimeType":"audio/ogg; codecs=opus",
            "fileUrl":ARQUIVO["url"]}]),ARQUIVO)
        self.assertIsNone(a.localizar([{"type":"file","fileMimeType":"application/pdf"}]))
        resultado=a.processar(ARQUIVO)
        self.assertEqual(resultado["fala"],"Quero renegociar")
        self.assertFalse(self.get.call_args.kwargs["allow_redirects"])
        self.assertNotIn("X-API-TOKEN",self.get.call_args.kwargs["headers"])
        registro=self.banco.call_args.kwargs["json"]
        self.assertNotIn("assinatura",str(registro))
        self.assertEqual(a.cifra().decrypt(registro["conteudo"].encode()),DADOS)
        req=MagicMock()
        req.state.perfil={"permissoes":["admin"]}
        self.banco.return_value=[registro]
        resposta=a.reproduzir(registro["id"],req)
        self.assertEqual(resposta.body,DADOS)
        self.assertIn("no-store",resposta.headers["cache-control"])

    def test_arquivos_recusados(self):
        for url in ("https://outro.invalid/audio","http://media.zenvia.com/a","https://media.zenvia.com@localhost/a"):
            self.assertIsNone(a.processar({"url":url})["audio_id"])
        self.get.assert_not_called()
        self.arq.status_code=302
        self.assertIsNone(a.processar(ARQUIVO)["audio_id"])
        self.arq.status_code=200
        self.arq.headers={"Content-Length":str(a.LIMITE+1)}
        self.assertIsNone(a.processar(ARQUIVO)["audio_id"])
        self.arq.headers={}
        self.arq.iter_content.return_value=[b"<html>"]
        self.assertIsNone(a.processar(ARQUIVO)["audio_id"])
        self.post.assert_not_called()

    def test_acesso_restrito(self):
        self.assertNotIn("envios",areas(BASE+"/audios/{identificador}",None))
        self.banco.return_value=[]
        req=MagicMock()
        req.state.perfil={"permissoes":["historico"]}
        with self.assertRaises(HTTPException) as exc:
            a.reproduzir(uuid4(),req)
        self.assertEqual(exc.exception.status_code,404)
        self.assertEqual(self.banco.call_count,1)
        self.banco.assert_called_with("/rest/v1/zenvia_respostas_manuais",params=self.banco.call_args.kwargs["params"])

    def test_negociacao_e_cpf(self):
        estado=self.conversa()
        self.assertEqual(estado["negociacao"]["etapa"],"cpf")
        self.assertTrue(estado["atendimento"]["mensagens"][0]["audio_id"])
        self.assertNotIn("assinatura",str(estado))
        estado=self.conversa(estado)
        self.post.assert_called_once()
        self.assertIn("digite o CPF",estado["atendimento"]["mensagens"][-1]["texto"])

    def test_sim_por_audio_nao_confirma(self):
        self.post.return_value.json.return_value={"text":"sim"}
        estado=self.conversa({"atendimento":{"status":"laura","mensagens":[]},
                              "negociacao":{"etapa":"confirmar"}})
        self.post.assert_not_called()
        self.assertEqual(estado["negociacao"]["etapa"],"confirmar")
        self.assertIn("SIM, CORRIGIR",estado["atendimento"]["mensagens"][-1]["texto"])

    def test_boleto(self):
        self.post.return_value.json.return_value={"text":"Quero a segunda via do boleto"}
        with patch.object(laura,"_validar_canal"):
            estado=self.conversa()
        self.assertEqual(estado["segunda_via"]["etapa"],"documento")

    def test_incompreensivel(self):
        self.post.return_value.json.return_value={"text":"[inaudível]"}
        chat=self.conversa()["atendimento"]
        self.assertEqual(chat["status"],"aguardando")
        self.assertTrue(chat["mensagens"][0]["audio_id"])

    def test_falha_transcricao(self):
        self.post.side_effect=requests.Timeout()
        chat=self.conversa()["atendimento"]
        self.assertEqual(chat["status"],"aguardando")
        self.assertTrue(chat["mensagens"][0]["audio_id"])

    def test_conversa_humana(self):
        chat=self.conversa({"atendimento":{"status":"em_atendimento","mensagens":[]}})["atendimento"]
        self.assertTrue(chat["mensagens"][0]["audio_id"])
        self.assertEqual(chat["status"],"em_atendimento")
        self.enviar.assert_not_called()

    def test_historico(self):
        db=MagicMock()
        a.registrar_resposta(db,"evento",ARQUIVO,"[Áudio recebido]")
        dados=db.table().update.call_args.args[0]
        self.assertTrue(dados["audio_id"])
        self.assertIn("Transcrição automática",dados["texto"])

    def test_fora_do_piloto(self):
        tarefas=BackgroundTasks()
        with patch.dict(os.environ,LACA_LAURA_CAIXA_ATIVA="1",LACA_AUDIO_ATIVO="piloto"):
            bot.encaminhar_chatbot(MagicMock(),tarefas,"559184095229","5591000000000","teste",
                                    datetime.now(timezone.utc),None,ARQUIVO)
        self.assertIsNone(tarefas.tasks[0].args[-1])
        self.get.assert_not_called()

    def test_webhook_e_reentrega(self):
        self.canal["piloto_audio"]=True
        self.enterContext(patch.dict(os.environ,LACA_AUDIO_ATIVO="piloto"))
        db=MagicMock()
        evento={"type":"MESSAGE","message":{"id":"teste","direction":"IN","channel":"whatsapp",
            "timestamp":datetime.now(timezone.utc).isoformat(),"from":"5591000000000","to":"559184095229",
            "contents":[{"type":"file","fileMimeType":"audio/ogg","fileUrl":ARQUIVO["url"]}]}}
        db.table().select().eq().limit().execute().data=[]
        with patch.object(webhook,"banco",return_value=db),patch.dict(os.environ,LACA_LAURA_CAIXA_ATIVA="1"):
            # O webhook usa a função importada, que consulta a configuração simulada.
            tarefas=BackgroundTasks()
            webhook.receber_resposta(evento,tarefas)
            self.assertEqual(len(tarefas.tasks),1)
            tarefa=tarefas.tasks[0]
            db.table().upsert().execute().data=[]
            tarefa.func(*tarefa.args)
            self.post.assert_not_called()
            db.table().upsert().execute().data=[{}]
            tarefa.func(*tarefa.args)
            self.post.assert_called_once()
            salvo=db.table().update.call_args.args[0]["estado"]
            self.assertTrue(salvo["atendimento"]["mensagens"][0]["audio_id"])
            self.assertEqual(salvo["negociacao"]["etapa"],"cpf")
