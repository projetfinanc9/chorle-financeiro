import base64
import json
from unittest import TestCase
from unittest.mock import patch
from fastapi import FastAPI, Depends, HTTPException
from fastapi.testclient import TestClient
import acessos as a

ID = "b5c433ad-22b2-47f7-a696-9ebac37da021"
ADMIN = "b5c433ad-22b2-47f7-a696-9ebac37da022"
USER = {"id": ID, "email": "teste@example.test", "permissoes": ["envios"]}


class SenhasProvisorias(TestCase):
    def setUp(self):
        app = FastAPI(dependencies=[Depends(a.proteger)])
        app.include_router(a.router)
        self.client = TestClient(app, headers={"Authorization": "Bearer simulado"})
        self.api = self.enterContext(patch("acessos.supa"))

    def respostas(self, *rows, admin=True):
        perfil = dict(id=ADMIN, email="admin@example.test", email_confirmed_at="ok",
                      permissoes=["admin"] if admin else ["envios"])
        self.api.side_effect = [perfil, [perfil], *rows]

    def test_cria_sem_email(self):
        self.respostas([], USER, None)
        r = self.client.post("/equipe", json={"email":USER["email"],"nome":"Exemplo","permissoes":["envios"]})
        self.assertEqual(r.status_code,200)
        self.assertEqual(r.headers["cache-control"],"no-store")
        self.assertEqual([c.args[0] for c in self.api.call_args_list[-2:]], [a.AUTH, a.EQUIPE])
        dados = self.api.call_args_list[-2].kwargs["json"]
        self.assertTrue(dados["email_confirm"])
        self.assertEqual(dados["app_metadata"]["laca_nome"], "Exemplo")
        self.assertTrue(dados["app_metadata"]["laca_provisoria"])
        self.assertGreaterEqual(len(dados["password"]),24)
        self.assertEqual(r.json()["provisoria"], dados["password"])
        self.assertNotIn(dados["password"],str(self.api.call_args))

    def sessao(self, idade=0, metodo="password", atraso=0):
        agora = int(a.time.time())
        meta = dict(laca_provisoria="versao",laca_emissao=agora-idade)
        dados = dict(sub=ID,amr=[dict(method=metodo,timestamp=agora-atraso)])
        payload = base64.urlsafe_b64encode(json.dumps(dados).encode()).decode().rstrip("=")
        self.client.headers["Authorization"]="Bearer exemplo."+payload+".teste"
        self.usuario = dict(USER, email_confirmed_at="ok",app_metadata=meta)
        self.api.side_effect=[self.usuario,[USER],self.usuario,{}]

    def test_acesso_restrito(self):
        self.sessao()
        self.assertEqual(self.client.get("/equipe/eu").json(),dict(USER,trocar_senha=True,permissoes=[]))
        self.sessao()
        self.assertEqual(self.client.get("/equipe").status_code,403)

    def test_expirada(self):
        self.sessao(idade=86400)
        self.assertEqual(self.client.get("/equipe/eu").status_code,403)

    def test_sessao_anterior_ou_link(self):
        self.sessao(atraso=90)
        self.assertEqual(self.client.get("/equipe/eu").status_code,401)
        self.sessao(metodo="otp")
        self.assertEqual(self.client.get("/equipe/eu").status_code,401)

    def test_troca_obrigatoria(self):
        self.sessao()
        r=self.client.post("/equipe/primeira-senha",json={"senha":"Exemplo-longo-2027!"})
        self.assertEqual(r.status_code,200)
        self.assertEqual(self.api.call_args_list[-2].args,("/auth/v1/user","PUT"))
        self.assertEqual(self.api.call_args.args,(a.AUTH+"/"+ID,"PUT"))
        self.assertIsNone(self.api.call_args.kwargs["json"]["app_metadata"]["laca_provisoria"])

    def test_senha_curta(self):
        self.sessao()
        r=self.client.post("/equipe/primeira-senha",json={"senha":"curta"})
        self.assertEqual(r.status_code,422)
        self.assertNotIn("curta",r.text)
        self.assertEqual(self.api.call_count,2)

    def test_senha_rejeitada_nao_libera(self):
        self.sessao()
        self.api.side_effect=[self.usuario,[USER],HTTPException(422,"Senha já usada")]
        r=self.client.post("/equipe/primeira-senha",json={"senha":"Exemplo-longo-2027!"})
        self.assertEqual(r.status_code,422)
        self.assertEqual(self.api.call_count,3)

    def test_permissoes_sem_email(self):
        self.respostas([USER], [USER])
        r = self.client.post("/equipe", json=USER)
        self.assertEqual(r.status_code,200)
        self.assertEqual(self.api.call_args.args,(a.EQUIPE,"PATCH"))

    def test_lista_restrita(self):
        self.respostas([USER.copy()], {"users":[dict(USER,last_sign_in_at="ontem",extra="privado")]})
        self.assertEqual(self.client.get("/equipe").json(),[dict(USER,ultimo_login="ontem")])

    def test_redefinir(self):
        self.respostas([USER],USER,USER)
        r=self.client.post(f"/equipe/{ID}/provisoria",json={"email":"outro@example.test"})
        self.assertEqual(r.status_code,200)
        self.assertEqual(r.json()["email"],USER["email"])
        self.assertEqual(self.api.call_args.args,(a.AUTH+"/"+ID,"PUT"))
        self.assertNotIn("email",self.api.call_args.kwargs["json"])

    def test_reset_proprio(self):
        self.respostas()
        self.assertEqual(self.client.post(f"/equipe/{ADMIN}/provisoria").status_code,403)

    def test_suspenso(self):
        self.respostas([dict(USER,permissoes=[])])
        self.assertEqual(self.client.post(f"/equipe/{ID}/provisoria").status_code,409)

    def test_sem_admin(self):
        for rota in ["provisoria","email"]:
            self.respostas(admin=False)
            self.assertEqual(self.client.post(f"/equipe/{ID}/{rota}",json=USER).status_code,403)

    def test_proprio_acesso(self):
        self.respostas()
        self.assertEqual(self.client.post(f"/equipe/{ADMIN}/email",json=USER).status_code,403)

    def test_troca(self):
        self.respostas([USER],[],USER,{"id":"novo"},[USER])
        r=self.client.post(f"/equipe/{ID}/email",json={"email":"novo@example.test"})
        self.assertEqual(r.status_code,200)
        troca=self.api.call_args
        self.assertEqual(troca.args,(a.EQUIPE,"PATCH"))
        self.assertEqual(troca.kwargs["json"],dict(id="novo",email="novo@example.test"))
        self.assertEqual(r.json()["email"],"novo@example.test")

    def test_endereco_duplicado(self):
        self.respostas([USER],[USER])
        self.assertEqual(self.client.post(f"/equipe/{ID}/email",json=USER).status_code,409)
