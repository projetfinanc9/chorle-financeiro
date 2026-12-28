from unittest import TestCase
from unittest.mock import patch
from fastapi import FastAPI, Depends, HTTPException
from fastapi.testclient import TestClient
import acessos as a

ID = "b5c433ad-22b2-47f7-a696-9ebac37da021"
ADMIN = "b5c433ad-22b2-47f7-a696-9ebac37da022"
USER = {"id": ID, "email": "teste@example.test", "permissoes": ["envios"]}


class Convites(TestCase):
    def setUp(self):
        app = FastAPI(dependencies=[Depends(a.proteger)])
        app.include_router(a.router)
        self.client = TestClient(app, headers={"Authorization": "Bearer simulado"})
        self.api = self.enterContext(patch("acessos.supa"))

    def respostas(self, *rows, admin=True):
        perfil = dict(id=ADMIN, email="admin@example.test", email_confirmed_at="ok",
                      permissoes=["admin"] if admin else ["envios"])
        self.api.side_effect = [perfil, [perfil], *rows]

    def test_cria_antes_de_convidar(self):
        self.respostas([], USER, None, {})
        r = self.client.post("/equipe", json={"email":USER["email"],"permissoes":["envios"]})
        self.assertEqual(r.status_code, 200)
        self.assertEqual([c.args[0] for c in self.api.call_args_list[-3:]],
                         [a.AUTH, a.EQUIPE, "/auth/v1/otp"])
        self.assertFalse(self.api.call_args.kwargs["json"]["create_user"])

    def test_limite_preserva_cadastro(self):
        self.respostas([], USER, None, HTTPException(429,"Aguarde"))
        r = self.client.post("/equipe", json={"email":USER["email"],"permissoes":["envios"]})
        self.assertIn("Cadastro salvo", r.json()["aviso"])
        self.assertIn("Aguarde", r.json()["aviso"])

    def test_permissoes_sem_email(self):
        self.respostas([USER], [USER])
        r = self.client.post("/equipe", json=USER)
        self.assertEqual(r.status_code,200)
        self.assertEqual(self.api.call_args.args,(a.EQUIPE,"PATCH"))

    def test_lista_restrita(self):
        self.respostas([USER.copy()], {"users":[dict(USER,last_sign_in_at="ontem",extra="privado")]})
        self.assertEqual(self.client.get("/equipe").json(),[dict(USER,ultimo_login="ontem")])

    def test_destino_do_servidor(self):
        for tipo,login,rota in [("convite",None,"otp"),("senha","ontem","recover")]:
            self.respostas([USER], dict(USER,last_sign_in_at=login),{})
            r=self.client.post(f"/equipe/{ID}/link?tipo={tipo}",json={"email":"outro@example.test"})
            self.assertEqual(r.status_code,200)
            self.assertEqual(self.api.call_args.args[0],"/auth/v1/"+rota)
            self.assertEqual(self.api.call_args.kwargs["json"]["email"],USER["email"])

    def test_suspenso(self):
        self.respostas([dict(USER,permissoes=[])])
        self.assertEqual(self.client.post(f"/equipe/{ID}/link?tipo=convite").status_code,409)

    def test_sem_admin(self):
        for rota in ["link?tipo=senha","email"]:
            self.respostas(admin=False)
            self.assertEqual(self.client.post(f"/equipe/{ID}/{rota}",json=USER).status_code,403)

    def test_proprio_acesso(self):
        self.respostas()
        self.assertEqual(self.client.post(f"/equipe/{ADMIN}/email",json=USER).status_code,403)

    def test_troca(self):
        self.respostas([USER],[],{"id":"novo"},[USER],{})
        r=self.client.post(f"/equipe/{ID}/email",json={"email":"novo@example.test"})
        self.assertEqual(r.status_code,200)
        troca=self.api.call_args_list[-2]
        self.assertEqual(troca.args,(a.EQUIPE,"PATCH"))
        self.assertEqual(troca.kwargs["json"],dict(id="novo",email="novo@example.test"))
        self.assertEqual(self.api.call_args.kwargs["json"]["email"],"novo@example.test")

    def test_endereco_duplicado(self):
        self.respostas([USER],[USER])
        self.assertEqual(self.client.post(f"/equipe/{ID}/email",json=USER).status_code,409)
