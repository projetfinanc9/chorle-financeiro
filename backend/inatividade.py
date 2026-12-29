"""Avisos de atendimento via Zenvia. Só processa turnos iniciados com o recurso instalado."""
from datetime import datetime, timedelta, timezone
import logging
from uuid import uuid4

import requests
from fastapi import HTTPException, Request
from pydantic import BaseModel, Field
from acessos import supa
from controle_assistentes import admin, router

PRAZOS = "/rest/v1/laca_prazos"
SESSOES = "/rest/v1/laca_chatbot_sessoes"


class Prazos(BaseModel):
    ativo: bool = Field(strict=True)
    manual: bool = Field(strict=True)
    aviso: int = Field(strict=True, ge=1, le=720)
    espera: int = Field(strict=True, ge=1, le=120)


def configuracao():
    rows = supa(PRAZOS, params={"id":"eq.1"})
    if not rows:
        raise HTTPException(503, "Prazos não disponíveis.")
    return rows[0]


@router.get("/prazos")
def consultar_prazos(request: Request):
    admin(request)
    return configuracao()


@router.post("/prazos")
def salvar_prazos(request: Request, dados: Prazos):
    autor = admin(request)
    valores = dict(**dados.model_dump(), autor=autor)
    if not dados.ativo or not configuracao()["ativo"]:
        valores["alterado_em"] = datetime.now(timezone.utc).isoformat()
    return supa(PRAZOS,"PATCH",params={"id":"eq.1"},json=valores,devolver=True)[0]


def armar(estado, agora):
    for campo in ("enviando_aviso","etapa_aviso","desde_aviso","espera_aviso"):
        estado.pop(campo,None)
    conversa = estado.get("atendimento", {})
    if conversa.get("status") == "laura" and conversa.get("assistente"):
        estado.update(etapa_aviso="avisar", desde_aviso=agora.isoformat())


def notificar(conversa, etapa, agora, espera=5):
    from laura_atendimento import registrar
    from zenvia_chatbot import configuracao as canal_atual, responder, texto
    import bloqueios
    nome = conversa.get("assistente", "Laura")
    try:
        if datetime.fromisoformat(conversa["ultima_entrada"]) <= agora-timedelta(hours=24):
            return "Janela de resposta expirada"
        canal = canal_atual(conversa["remetente"], conversa["telefone"])
        if not canal or canal.get("empresa") != conversa["empresa"]:
            return "Canal indisponível para este contato"
        if bloqueios.restrito(numero=conversa["telefone"]):
            return "Contato não autorizado para aviso automático"
        if etapa == "avisar":
            prazo = "1 minuto" if espera == 1 else f"{espera} minutos"
            fala = (f"Oi! Aqui é a {nome}. Ainda está por aí? 😊 Se você não responder nos próximos "
                    f"{prazo}, vou encerrar o atendimento. Pode me chamar de novo quando precisar.")
        elif etapa == "encerrar":
            fala = (f"Como não recebi uma resposta, vou encerrar por aqui. Quando precisar, "
                    f"é só mandar uma nova mensagem. Até mais! 😊\n{nome}")
        else:
            fala = (f"Agradecemos pelo contato! Seu atendimento foi encerrado. Se precisar de mais "
                    f"alguma informação, é só chamar. Tenha um excelente dia! 😊\n{nome} e equipe do Financeiro")
        try:
            ok = responder(conversa["remetente"], conversa["telefone"], str(uuid4()), texto(fala))
        except requests.RequestException:
            ok = False
        registrar(conversa, nome, fala, agora, "aceita" if ok else "sem confirmação")
        return "aceita" if ok else "Envio sem confirmação da Zenvia"
    except (HTTPException, ValueError, KeyError, TypeError, requests.RequestException):
        return "Não foi possível validar o envio"


def encerrar_manual(conversa, agora):
    try:
        if not configuracao()["manual"]:
            return "Aviso manual desativado"
    except HTTPException:
        return "Configuração de avisos indisponível"
    return notificar(conversa, "manual", agora)


def processar(linha, cfg, agora):
    estado = linha["estado"]
    conversa = estado["atendimento"]
    etapa = estado.get("etapa_aviso")
    if not cfg["ativo"] or conversa["status"] != "laura" or etapa not in ("avisar","encerrar"):
        return
    desde = datetime.fromisoformat(estado["desde_aviso"])
    minutos = cfg["aviso"] if etapa == "avisar" else estado["espera_aviso"]
    if desde < datetime.fromisoformat(cfg["alterado_em"]) or agora < desde+timedelta(minutes=minutos):
        return
    # Consumir o agendamento na reserva evita reenviar após falha de rede.
    novo = {"atendimento": conversa, "assunto":"inicio"}
    if estado.get("memoria"):
        novo["memoria"] = estado["memoria"]
    if etapa == "avisar":
        novo = {k:v for k,v in estado.items() if k not in ("etapa_aviso","desde_aviso","espera_aviso")}
    chave = {"id":"eq."+str(linha["id"]), "revisao":f"eq.{linha['revisao']}"}
    rev = linha["revisao"]+1
    reserva = supa(SESSOES,"PATCH",devolver=True,
        params={**chave,"ocupado_ate":"lte."+agora.isoformat(),"select":"id"},
        json={"estado":{**novo,"enviando_aviso":True},"revisao":rev,
              "ocupado_ate":(agora+timedelta(seconds=45)).isoformat()})
    if not reserva:
        return
    resultado = notificar(conversa, etapa, agora, cfg["espera"])
    fim = datetime.now(timezone.utc)
    if etapa == "avisar":
        novo.update(etapa_aviso="encerrar", desde_aviso=fim.isoformat(), espera_aviso=cfg["espera"])
        conversa["aviso_inatividade"] = resultado
    else:
        conversa.update(status="inativa", atualizado_em=fim.isoformat(), aviso_final=resultado,
                        motivo="Inatividade")
        novo = {"atendimento":conversa,"assunto":"inicio", **({"memoria":estado["memoria"]} if estado.get("memoria") else {})}
    supa(SESSOES,"PATCH",params={**chave,"revisao":f"eq.{rev}"},
         json={"estado":novo,"ocupado_ate":fim.isoformat()})


def executar():
    try:
        cfg = configuracao()
        rows = supa("/rest/v1/laca_inativas",params={"order":"estado->>desde_aviso.asc","limit":25})
        for linha in rows:
            try:
                processar(linha,cfg,datetime.now(timezone.utc))
            except Exception:
                logging.exception("Falha ao processar inatividade")
    except HTTPException:
        logging.warning("Não foi possível carregar os prazos de atendimento")
