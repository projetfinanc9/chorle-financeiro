"""Medição das tentativas de API do LACA. Nunca registra caminhos, documentos ou respostas."""
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime
from zoneinfo import ZoneInfo
from urllib.parse import urlsplit
import logging

import requests
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field
from acessos import supa

router = APIRouter(prefix="/consumo-sienge")
origem = ContextVar("origem_sienge", default="outros")
COTA = "/rest/v1/laca_cota"


@contextmanager
def escopo(nome):
    anterior = origem.set(nome)
    try:
        yield
    finally:
        origem.reset(anterior)


def medir(url):
    if urlsplit(url).hostname != "api.sienge.com.br":
        return
    categoria = origem.get()
    try:
        autorizado = supa("/rest/v1/rpc/laca_contar", "POST", devolver=True,
                          json={"p_origem": categoria})
    except HTTPException:
        if categoria in ("inadimplencia", "cobranca"):
            raise HTTPException(503, "Não foi possível conferir o limite do LACA. Confira o lote antes de repetir.")
        logging.warning("Medição do Sienge indisponível.")
        return
    if autorizado is False:
        raise HTTPException(429, "Limite diário do LACA atingido. Confira os envios já realizados e ajuste em Configurações.")
    if autorizado is not True:
        raise HTTPException(503, "Resposta inválida do monitor de consumo.")


def get(url, **kwargs):
    medir(url)
    return requests.get(url, **kwargs)


def put(url, **kwargs):
    medir(url)
    return requests.put(url, **kwargs)


class Limite(BaseModel):
    limite: int = Field(ge=1, le=1000, strict=True)
    bloquear: bool = Field(strict=True)


@router.get("")
def consumo():
    dia = datetime.now(ZoneInfo("America/Sao_Paulo")).date().isoformat()
    cfg = supa(COTA, params={"id":"eq.1", "select":"limite,bloquear"})[0]
    itens = supa("/rest/v1/laca_consumo", params={"dia":"eq." + dia})
    return {**cfg, "dia":dia, "itens":itens}


@router.post("")
def ajustar(dados: Limite, request: Request):
    supa(COTA, "PATCH", params={"id":"eq.1"},
         json={**dados.model_dump(), "autor":request.state.perfil["email"]})
    return consumo()
