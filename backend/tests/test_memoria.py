import os
from datetime import datetime, timedelta, timezone
from unittest import TestCase
from unittest.mock import patch

import memoria
import laura_atendimento as caixa
import zenvia_chatbot as bot


class Memoria(TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, LACA_LAURA_SEGUNDA_VIA="1",
            LACA_CHATBOT_SEGREDO="x"*32, LACA_MEMORIA="1"))
        self.canal = dict(modo="laura_multi", piloto_linguagem=True, empresa=7,
                          empreendimento=53, centro=53, ia=True)
        self.enterContext(patch.object(bot, "configuracao", return_value=self.canal))
        self.enterContext(patch.object(caixa, "_validar_canal", return_value="Flores"))
        self.enterContext(patch("bloqueios.restrito", return_value=False))
        self.enviar = self.enterContext(patch.object(bot, "responder", return_value=True))
        self.ia = self.enterContext(patch("requests.post"))
        self.titular = self.enterContext(patch.object(bot, "confirmar_titular", return_value=(17, None)))
        self.enterContext(patch("laura_negociacao.pendencias",return_value={
            "parcelas":["exemplo"],"total":"teste","consulta":"hoje"}))
        self.estado = {}

    def falar(self, texto):
        self.estado = caixa.tratar_conversa(self.estado,"canal","teste","id",texto,self.canal)
        return self.estado["atendimento"]

    def proposta(self):
        for t in ["negociar","00000000000","entrada e 3 vezes","sexta","sim"]:
            self.falar(t)
        self.assertEqual(self.estado["atendimento"]["status"], "aguardando")
        self.assertNotIn("00000000000",str(self.estado["memoria"]))
        self.assertEqual(self.falar("pode encerrar")["status"],"encerrada")
        self.falar("Já verificaram minha proposta?")
        self.assertNotIn("entrada e 3 vezes",str(self.estado["atendimento"]))
        self.assertEqual(self.titular.call_count,1)

    def test_retorno(self):
        self.proposta()
        a = self.falar("000.000.000-00")
        self.assertEqual(self.titular.call_count,2)
        self.assertEqual(a["status"],"aguardando")
        self.assertEqual(a["proposta_anterior"]["proposta"],"entrada e 3 vezes")
        self.assertNotIn("entrada e 3 vezes",str(self.enviar.call_args))
        self.assertNotIn("000.000",str(a))
        self.ia.assert_not_called()

    def test_mudou_titular(self):
        self.proposta()
        self.titular.return_value = (18,None)
        self.assertNotIn("proposta_anterior",self.falar("00000000000"))

    def test_mudou_canal(self):
        self.proposta()
        self.canal["empreendimento"] = 99
        self.assertNotIn("proposta_anterior",self.falar("00000000000"))

    def test_validade(self):
        self.proposta()
        self.estado["memoria"]["proposta"]["quando"] = (datetime.now(timezone.utc)-timedelta(days=31)).isoformat()
        self.assertNotIn("proposta_anterior",self.falar("00000000000"))
        self.assertNotIn("proposta",self.estado["memoria"])

    def test_retorno_boleto(self):
        self.estado["memoria"]={"boleto":{"quando":datetime.now(timezone.utc).isoformat(),
            "titular":memoria.chave(self.canal,"canal","teste",17)}}
        self.falar("meu último boleto")
        self.falar("00000000000")
        self.assertEqual(self.estado["assunto"],"confirmar_boleto")
        self.falar("sim")
        self.assertEqual(self.estado["segunda_via"]["etapa"],"documento")

    def test_desativado(self):
        self.canal["piloto_linguagem"]=False
        self.falar("minha proposta")
        self.assertNotIn("retorno",self.estado)
        self.titular.assert_not_called()
