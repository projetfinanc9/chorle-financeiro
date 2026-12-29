"""Autorização por área para as rotas do painel."""
import os
from uuid import UUID
import base64
import json
import secrets
import time
import re
import requests
from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, SecretStr, Field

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
        if method == "PUT" and path == "/auth/v1/user" and r.status_code in (400, 422):
            raise HTTPException(422, "Escolha uma senha forte e diferente da atual.")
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
    if path == BASE + "/audios/{identificador}":
        return {"historico","atendimento","chatbot"}
    if path in (BASE + "/dashboard", BASE + "/dashboard/atividade"):
        return {"inicio"}
    if path.startswith(BASE + "/historico"):
        return {"historico"}
    if path == CAIXA + "/indicadores":
        return {"inicio", "atendimento"}
    if path == CAIXA + "/configuracao":
        return {"chatbot", "atendimento"}
    if path == CAIXA:
        if status in ("resolvida","inativa"):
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
    meta = user.get("app_metadata") or {}
    if meta.get("laca_emissao"):
        # O mesmo token já foi validado por /auth/v1/user. Não aceitar sessões
        # anteriores à redefinição, mesmo quando o token é renovado.
        try:
            claims = json.loads(base64.urlsafe_b64decode(token.split(".")[1]+"==="))
            valido = claims["sub"] == user["id"] and any(
                m["method"] == "password" and m["timestamp"] >= meta["laca_emissao"]
                for m in claims.get("amr", []))
        except (IndexError, KeyError, ValueError, TypeError, AttributeError):
            valido = False
        if not valido:
            raise HTTPException(401, "Entre novamente com e-mail e senha.")
    if meta.get("laca_provisoria"):
        if time.time() >= meta["laca_emissao"] + 86400:
            raise HTTPException(403, "Senha provisória expirada. Solicite outra ao administrador.")
        if path not in ("/equipe/eu", "/equipe/primeira-senha"):
            raise HTTPException(403, "Defina sua senha pessoal antes de continuar.")
        request.state.perfil = dict(perfil, permissoes=[], trocar_senha=True)
        request.state.versao = meta["laca_provisoria"]
        return
    if path == "/equipe/primeira-senha":
        raise HTTPException(409, "A senha já foi definida.")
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
                    meta = usuario.get("app_metadata") or {}
                    if meta.get("laca_nome"):
                        perfil["nome"] = meta["laca_nome"]
                    if meta.get("laca_provisoria"):
                        perfil["trocar_senha"] = True
                    perfil["ultimo_login"] = usuario.get("last_sign_in_at")
            if len(usuarios) < 100:
                break
            pagina += 1
    except (HTTPException, KeyError, TypeError):
        # Manter a edição de permissões disponível mesmo sem o histórico de autenticação.
        pass
    return rows


def gerar(email, response, identificador=None, nome=""):
    response.headers["Cache-Control"] = "no-store"
    caracteres = list(secrets.token_urlsafe(18))
    caracteres.extend(secrets.choice(grupo) for grupo in ("abcdefghjkmnpqrstuvwxyz", "ABCDEFGHJKLMNPQRSTUVWXYZ", "23456789", "!@#$%"))
    secrets.SystemRandom().shuffle(caracteres)
    senha = "".join(caracteres)
    dados = {"password": senha, "email_confirm": True,
             "app_metadata": {"laca_provisoria": secrets.token_hex(16), "laca_emissao": int(time.time())}}
    if nome:
        dados["app_metadata"]["laca_nome"] = nome
    if identificador:
        destino = AUTH + "/" + str(identificador)
        if supa(destino).get("email", "").lower() != email.lower():
            raise HTTPException(409, "E-mail divergente. Atualize o cadastro.")
        usuario = supa(destino, "PUT", json=dados)
    else:
        usuario = supa(AUTH, "POST", json={**dados, "email":email})
    return usuario["id"], {"email":email, "provisoria":senha, "aviso":"Senha provisória gerada."}


class NovaSenha(BaseModel):
    senha: SecretStr


@router.post("/equipe/primeira-senha")
def primeira_senha(dados: NovaSenha, request: Request):
    senha = dados.senha.get_secret_value()
    if not 12 <= len(senha) <= 72 or len(senha.encode()) > 72 or not senha.strip():
        raise HTTPException(422, "Use pelo menos 12 caracteres e no máximo 72 bytes.")
    token = request.headers["authorization"].split(" ",1)[1]
    # A API do próprio usuário aplica a política do Auth e rejeita a senha atual.
    usuario = supa("/auth/v1/user", "PUT", token=token, json={"password":senha})
    if (usuario.get("app_metadata") or {}).get("laca_provisoria") != request.state.versao:
        raise HTTPException(409, "O acesso mudou. Fale com o administrador.")
    supa(AUTH + "/" + request.state.perfil["id"], "PUT",
         json={"app_metadata":{"laca_provisoria":None, "laca_emissao":int(time.time())+1}})
    return {"ok":True}


def obter_perfil(identificador, request):
    if str(identificador) == request.state.perfil["id"]:
        raise HTTPException(403, "Use o menu da sua conta.")
    rows = supa(EQUIPE, params={"id": "eq." + str(identificador)})
    if not rows:
        raise HTTPException(404, "Atualize a equipe e selecione o usuário novamente.")
    return rows[0]


@router.post("/equipe/{identificador}/provisoria")
def redefinir(identificador: UUID, request: Request, response: Response):
    perfil = obter_perfil(identificador, request)
    if not perfil["permissoes"]:
        raise HTTPException(409, "O acesso está suspenso.")
    return gerar(perfil["email"], response, identificador)[1]


class Endereco(BaseModel):
    email: str


@router.post("/equipe/{identificador}/email")
def trocar_email(identificador: UUID, dados: Endereco, request: Request, response: Response):
    perfil = obter_perfil(identificador, request)
    email = validar_email(dados.email)
    if supa(EQUIPE, params={"email": "eq." + email}):
        raise HTTPException(409, "Este e-mail já pertence à equipe.")
    # Uma nova identidade evita transferir senhas e sessões da conta anterior.
    anterior = supa(AUTH + "/" + str(identificador))
    novo, resultado = gerar(email, response, nome=(anterior.get("app_metadata") or {}).get("laca_nome",""))
    alterados = supa(EQUIPE, "PATCH", devolver=True,
                     params={"id": "eq." + str(identificador), "email": "eq." + perfil["email"]},
                     json={"id": novo, "email": email})
    if not alterados:
        raise HTTPException(409, "Cadastro alterado por outro administrador. Atualize a lista.")
    if not alterados[0]["permissoes"]:
        return {"aviso": "E-mail atualizado. O acesso continua suspenso."}
    return resultado


class Cadastro(Endereco):
    nome: str = Field(default="", max_length=100)
    permissoes: list[str]
    id: UUID | None = None


@router.post("/equipe")
def salvar(dados: Cadastro, request: Request, response: Response):
    email = validar_email(dados.email)
    if email == request.state.perfil["email"].lower() or set(dados.permissoes) - AREAS:
        raise HTTPException(403, "Não é possível alterar esse acesso.")
    rows = supa(EQUIPE, params={"email": "eq." + email})
    permissoes = sorted(set(dados.permissoes))
    if rows:
        anterior = rows[0]
        if "id" in dados.model_fields_set and str(dados.id) != anterior["id"]:
            raise HTTPException(409, "Atualize a lista antes de editar.")
        reativar = bool(permissoes and not anterior["permissoes"])
        if reativar:
            _, resultado = gerar(email, response, anterior["id"])
        if not supa(EQUIPE, "PATCH", devolver=True, params={"id": "eq." + anterior["id"]},
                    json={"permissoes": permissoes}):
            raise HTTPException(409, "Atualize a equipe.")
        if reativar:
            return resultado
        return {"aviso": "Permissões atualizadas." if permissoes else "Acesso suspenso."}
    if dados.id:
        raise HTTPException(409, "O cadastro mudou. Atualize a equipe.")
    if not permissoes:
        raise HTTPException(422, "Escolha ao menos uma área.")
    identificador, resultado = gerar(email, response, nome=dados.nome.strip())
    supa(EQUIPE, "POST", append_only=True, json={"id": identificador, "email": email, "permissoes": permissoes})
    return resultado
