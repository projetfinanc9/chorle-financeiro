"""Autorização por área para as rotas do painel."""
import os
from uuid import UUID
from typing import Literal
import re
import requests
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

router = APIRouter()
BASE = "/zenvia/cobranca-manual"
CAIXA = BASE + "/laura/atendimentos"
AREAS = {"inicio", "envios", "historico", "atendimento", "chatbot", "admin"}
PUBLICAS = {"/", BASE + "/webhook/respostas", BASE + "/agendamentos/processar",
            BASE + "/pdf/{nome}", "/privacy-policy"}


def supa(path, method="GET", token=None, append_only=False, devolver=False, **kwargs):
    key = os.getenv("SUPABASE_SERVICE_ROLE_KEY")
    url = os.getenv("SUPABASE_URL", "").rstrip("/")
    if not key or not url.startswith("https://"):
        raise HTTPException(503, "Configure o Supabase no servidor.")
    try:
        r = requests.request(method, url + path, headers={
            "apikey": key, "Authorization": "Bearer " + (token or key),
            "Prefer": ("return=representation" if devolver else
                       "return=minimal" if append_only else "resolution=merge-duplicates,return=minimal"),
        }, timeout=8, allow_redirects=False, **kwargs)
        if append_only and r.status_code == 409:
            raise HTTPException(409, "O painel mudou. Atualize antes de confirmar.")
        if r.status_code == 429:
            raise HTTPException(429, "Limite de solicitações atingido. Aguarde antes de tentar novamente.")
        if token and r.status_code in (401, 403):
            raise HTTPException(401, "Sessão inválida.")
        if path == "/rest/v1/laca_assistentes_log" and not 200 <= r.status_code < 300:
            raise HTTPException(503, "Falha no histórico das assistentes. Atualize o painel.")
        if path == "/auth/v1/admin/users" and r.status_code in (422, 400):
            raise HTTPException(409, "Confira o e-mail. Se já existe no Auth, vincule o ID na tabela de equipe.")
        if not 200 <= r.status_code < 300:
            raise HTTPException(503, "Falha ao consultar o cadastro da equipe.")
        return r.json() if r.content else None
    except (requests.RequestException, ValueError):
        raise HTTPException(503, "Serviço de acesso indisponível.")


def areas(path, status):
    if path in (BASE + "/dashboard", BASE + "/dashboard/atividade"):
        return {"inicio"}
    if path.startswith(BASE + "/historico"):
        return {"historico"}
    if path == CAIXA + "/indicadores":
        return {"inicio", "atendimento"}
    if path == CAIXA + "/configuracao":
        return {"chatbot", "atendimento"}
    if path == CAIXA:
        if status == "resolvida":
            return {"chatbot"}
        if status in ("aguardando", "em_atendimento", "encerrada"):
            return {"atendimento"}
        return set()
    if path == CAIXA + "/{identificador}":
        return {"atendimento"}
    if path.startswith(BASE + "/") or path == "/zenvia/previa":
        return {"envios"}
    return {"admin"}


def proteger(request: Request):
    path = request.scope["route"].path
    if path in PUBLICAS or hasattr(request.state, "perfil"):
        return
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise HTTPException(401, "Entre com seu e-mail.")
    user = supa("/auth/v1/user", token=token)
    if not user.get("email_confirmed_at"):
        raise HTTPException(403, "Confirme seu e-mail.")
    rows = supa("/rest/v1/laca_equipe", params={"id": "eq." + user["id"]})
    if not rows or rows[0]["email"].lower() != user["email"].lower() or not rows[0]["permissoes"]:
        raise HTTPException(403, "Solicite acesso ao administrador.")
    perfil = request.state.perfil = rows[0]
    permissoes = set(perfil["permissoes"])
    if path != "/equipe/eu" and "admin" not in permissoes and not permissoes.intersection(
        areas(path, request.query_params.get("status"))
    ):
        raise HTTPException(403, "Acesso restrito.")


@router.get("/equipe/eu")
def eu(request: Request):
    return request.state.perfil


EQUIPE = "/rest/v1/laca_equipe"
AUTH = "/auth/v1/admin/users"


def validar_email(valor):
    email = valor.strip().lower()
    if len(email) > 254 or not re.fullmatch(r"[a-z0-9._%+-]+@[a-z0-9.-]+\.[a-z]{2,}", email):
        raise HTTPException(422, "Confira o e-mail.")
    return email


@router.get("/equipe")
def equipe():
    rows = supa(EQUIPE, params={"order": "email.asc"})
    pendentes = {r["id"]: r for r in rows}
    pagina = 1
    try:
        while pendentes:
            usuarios = supa(AUTH, params={"page": pagina, "per_page": 100})["users"]
            for usuario in usuarios:
                perfil = pendentes.pop(usuario["id"], None)
                if perfil and perfil["email"].lower() == usuario.get("email", "").lower():
                    perfil["ultimo_login"] = usuario.get("last_sign_in_at")
            if len(usuarios) < 100:
                break
            pagina += 1
    except (HTTPException, KeyError, TypeError):
        # Manter a edição de permissões disponível mesmo sem o histórico de autenticação.
        pass
    return rows


def enviar_link(email, tipo):
    recuperacao = tipo == "senha"
    corpo = {"email": email}
    if not recuperacao:
        corpo["create_user"] = False
    supa("/auth/v1/recover" if recuperacao else "/auth/v1/otp", "POST", json=corpo,
         params={"redirect_to": os.getenv("LACA_URL_LOGIN") or "https://chorle-financeiro.vercel.app/"})
    return {"aviso": "Solicitação aceita. Confira a caixa de entrada e o spam de " + email + "."}


def convidar(email):
    try:
        return enviar_link(email, "convite")
    except HTTPException as erro:
        detalhe = erro.detail if erro.status_code == 429 else "Confira o serviço de e-mail do Supabase."
        return {"aviso": "Cadastro salvo. Envio do convite não confirmado. " + detalhe +
                " Use Reenviar convite para tentar novamente."}


def obter_perfil(identificador, request):
    if str(identificador) == request.state.perfil["id"]:
        raise HTTPException(403, "Use o menu da sua conta.")
    rows = supa(EQUIPE, params={"id": "eq." + str(identificador)})
    if not rows:
        raise HTTPException(404, "Atualize a equipe e selecione o usuário novamente.")
    return rows[0]


@router.post("/equipe/{identificador}/link")
def link(identificador: UUID, tipo: Literal["convite", "senha"], request: Request):
    perfil = obter_perfil(identificador, request)
    if not perfil["permissoes"]:
        raise HTTPException(409, "O acesso está suspenso.")
    usuario = supa(AUTH + "/" + str(identificador))
    if usuario.get("email", "").lower() != perfil["email"].lower():
        raise HTTPException(409, "O e-mail de autenticação diverge do cadastro.")
    if bool(usuario.get("last_sign_in_at")) != (tipo == "senha"):
        raise HTTPException(409, "O estado da conta mudou. Atualize a lista.")
    return enviar_link(perfil["email"], tipo)


class Endereco(BaseModel):
    email: str


@router.post("/equipe/{identificador}/email")
def trocar_email(identificador: UUID, dados: Endereco, request: Request):
    perfil = obter_perfil(identificador, request)
    email = validar_email(dados.email)
    if supa(EQUIPE, params={"email": "eq." + email}):
        raise HTTPException(409, "Este e-mail já pertence à equipe.")
    # Uma nova identidade evita transferir senhas e sessões da conta anterior.
    novo = supa(AUTH, "POST", json={"email": email})
    alterados = supa(EQUIPE, "PATCH", devolver=True,
                     params={"id": "eq." + str(identificador), "email": "eq." + perfil["email"]},
                     json={"id": novo["id"], "email": email})
    if not alterados:
        raise HTTPException(409, "Cadastro alterado por outro administrador. Atualize a lista.")
    if not alterados[0]["permissoes"]:
        return {"aviso": "E-mail atualizado. O acesso continua suspenso."}
    return convidar(email)


class Cadastro(Endereco):
    permissoes: list[str]
    id: UUID | None = None


@router.post("/equipe")
def salvar(dados: Cadastro, request: Request):
    email = validar_email(dados.email)
    if email == request.state.perfil["email"].lower() or set(dados.permissoes) - AREAS:
        raise HTTPException(403, "Não é possível alterar esse acesso.")
    rows = supa(EQUIPE, params={"email": "eq." + email})
    permissoes = sorted(set(dados.permissoes))
    if rows:
        anterior = rows[0]
        if "id" in dados.model_fields_set and str(dados.id) != anterior["id"]:
            raise HTTPException(409, "Atualize a lista antes de editar.")
        if not supa(EQUIPE, "PATCH", devolver=True, params={"id": "eq." + anterior["id"]},
                    json={"permissoes": permissoes}):
            raise HTTPException(409, "Atualize a equipe.")
        if permissoes and not anterior["permissoes"]:
            return convidar(email)
        return {"aviso": "Permissões atualizadas." if permissoes else "Acesso suspenso."}
    if dados.id:
        raise HTTPException(409, "O cadastro mudou. Atualize a equipe.")
    if not permissoes:
        raise HTTPException(422, "Escolha ao menos uma área.")
    user = supa(AUTH, "POST", json={"email": email})
    supa(EQUIPE, "POST", append_only=True, json={"id": user["id"], "email": email, "permissoes": permissoes})
    return convidar(email)
