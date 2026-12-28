from unittest import TestCase
from unittest.mock import patch
from fastapi import HTTPException
from acessos import areas
import consumo as c

URL="https://api.sienge.com.br/teste/public/api/v1/customers/1"


class Monitor(TestCase):
    def test_custo_da_leitura(self):
        with patch.object(c,"supa",side_effect=[[{"limite":400,"bloquear":False}],[]]), patch.object(c.requests,"get") as get:
            self.assertFalse(c.consumo()["bloquear"])
            get.assert_not_called()
        self.assertEqual(areas("/consumo-sienge",None),{"admin"})

    def test_sem_identificadores(self):
        with patch.object(c,"supa",return_value=True) as rpc, patch.object(c.requests,"get") as get:
            with c.escopo("inadimplencia"):
                c.get(URL)
            self.assertEqual(rpc.call_args.kwargs["json"],{"p_origem":"inadimplencia"})
            self.assertEqual(c.origem.get(),"outros")
            get.assert_called_once()
            c.get("https://example.test")
            rpc.assert_called_once()

    def test_limite_interrompe_antes_da_chamada(self):
        with patch.object(c,"supa",return_value=False), patch.object(c.requests,"get") as get:
            with self.assertRaises(HTTPException) as erro, c.escopo("cobranca"):
                c.get(URL)
            self.assertEqual(erro.exception.status_code,429)
            get.assert_not_called()
