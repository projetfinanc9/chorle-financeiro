"""Áudio do WhatsApp. Não salvar URL temporária, cabeçalhos nem mídia em logs."""
import base64
from datetime import datetime, timezone
import json
import logging
import os
import re
import time
from urllib.parse import urlsplit
from uuid import UUID, uuid4

from cryptography.fernet import Fernet, InvalidToken
from fastapi import APIRouter, HTTPException, Request, Response
import requests

from acessos import supa

router = APIRouter()
TABELA = "/rest/v1/laca_audios"
LIMITE = 5 * 1024 * 1024
log = logging.getLogger(__name__)


def modo_audio():
    return os.getenv("LACA_AUDIO_ATIVO","piloto")


def localizar(conteudos):
    if modo_audio() not in ("1","piloto") or not isinstance(conteudos, list):
        return None
    for item in conteudos[:15]:
        if not isinstance(item, dict):
            continue
        mime = str(item.get("fileMimeType") or item.get("mimeType") or "").lower()
        if item.get("type") == "audio" or mime.startswith("audio/") or mime.startswith("application/ogg"):
            return {"url": item.get("fileUrl")}


def formato(dados):
    if dados.startswith(b"OggS"):
        return "ogg", "audio/ogg"
    if dados.startswith(b"RIFF") and dados[8:12] == b"WAVE":
        return "wav", "audio/wav"
    if dados.startswith(b"ID3") or dados[:2] in (b"\xff\xfb", b"\xff\xf3", b"\xff\xf2"):
        return "mp3", "audio/mpeg"
    if dados[4:8] == b"ftyp":
        return "m4a", "audio/mp4"
    if dados.startswith(b"\x1a\x45\xdf\xa3"):
        return "webm", "audio/webm"
    raise ValueError("Formato indisponível")


def baixar(url):
    if not isinstance(url, str) or len(url)>4096 or "\\" in url:
        raise ValueError()
    partes = urlsplit(url)
    hosts = {h.strip().lower() for h in os.getenv("LACA_AUDIO_HOSTS","api.zenvia.com,media.zenvia.com,files.zenvia.com").split(",")}
    if (partes.scheme!="https" or not partes.hostname or partes.hostname not in hosts
            or partes.username is not None or partes.port not in (None,443) or partes.fragment):
        raise ValueError()
    cabecalhos = {"Accept-Encoding":"identity"}
    if partes.hostname == "api.zenvia.com" and re.match(r"^/v[12]/(?:files|media)/", partes.path):
        cabecalhos["X-API-TOKEN"] = os.environ["ZENVIA_API_TOKEN"]
    inicio = time.monotonic()
    with requests.get(url, headers=cabecalhos, timeout=(4,8), stream=True, allow_redirects=False) as r:
        if r.status_code != 200 or int(r.headers.get("Content-Length",0)) > LIMITE:
            raise ValueError()
        dados = bytearray()
        for bloco in r.iter_content(65536):
            if len(dados)+len(bloco)>LIMITE or time.monotonic()-inicio>15:
                raise ValueError()
            dados.extend(bloco)
    return bytes(dados)


def cifra():
    from zenvia_chatbot import digest
    if len(os.getenv("LACA_CHATBOT_SEGREDO",""))<32:
        raise ValueError()
    return Fernet(base64.urlsafe_b64encode(bytes.fromhex(digest("laca-audio-v1"))))


def transcrever(dados, ext, mime):
    chave = os.getenv("LACA_LAURA_OPENAI_KEY")
    if not chave:
        return ""
    r = requests.post("https://api.openai.com/v1/audio/transcriptions",
        headers={"Authorization":"Bearer "+chave},
        files={"file":("voz."+ext,dados,mime)},
        data={"model":os.getenv("LACA_AUDIO_MODELO","gpt-transcribe")},
        timeout=(4,25),allow_redirects=False)
    if r.status_code != 200:
        log.warning("Transcrição sem sucesso, HTTP %s",r.status_code)
        return ""
    fala = r.json().get("text")
    return fala.strip() if isinstance(fala,str) else ""


def processar(arquivo, permitir=True):
    resultado = {"audio_id":None,"fala":"","texto":"Áudio indisponível. Solicite o reenvio por escrito."}
    try:
        dados = baixar(arquivo["url"])
        ext,mime = formato(dados)
        chave = str(uuid4())
        supa(TABELA,"POST",append_only=True,json={"id":chave,"mime":mime,
            "conteudo":cifra().encrypt(dados).decode()})
        resultado.update(audio_id=chave,texto="Áudio recebido · transcrição indisponível")
        if not permitir:
            resultado["texto"]="Áudio recebido · etapa de confirmação por escrito"
            return resultado
        fala = transcrever(dados,ext,mime)
        if not fala or len(fala)>4000 or not re.search(r"[^\W\d_]",fala) or re.search(
                r"inaudível|ininteligível|sem fala|não foi possível transcrever|\[silêncio\]",fala,re.I):
            return resultado
        if re.search(r"@|sk-|https?://|(?:\d[ .()/\-]*){6}",fala,re.I):
            resultado["texto"]="Áudio recebido · dados omitidos na transcrição"
        else:
            resultado.update(fala=fala,texto="Transcrição automática · "+fala)
    except (ValueError, TypeError, KeyError, AttributeError, HTTPException, requests.RequestException) as exc:
        log.warning("Áudio indisponível na etapa de %s (%s)",
                    "transcrição" if resultado["audio_id"] else "arquivo",type(exc).__name__)
    return resultado


def permitido(chave, permissoes):
    if "admin" in permissoes:
        return True
    if "historico" in permissoes and supa("/rest/v1/zenvia_respostas_manuais",params={
            "select":"id","audio_id":"eq."+chave,"limit":1}):
        return True
    for area,tabela,status in (("atendimento","laca_chatbot_sessoes","aguardando,em_atendimento"),
                              ("atendimento","laca_conversas_finalizadas","encerrada"),
                              ("chatbot","laca_conversas_finalizadas","resolvida,inativa")):
        if area in permissoes and supa("/rest/v1/"+tabela,params={"select":"id","limit":1,
            "estado->atendimento->>status":"in.("+status+")",
            "estado":"cs."+json.dumps({"atendimento":{"mensagens":[{"audio_id":chave}]}})}):
            return True
    return False


@router.get("/audios/{identificador}")
def reproduzir(identificador:UUID, request:Request):
    chave = str(identificador)
    erro = HTTPException(404,"Áudio indisponível ou expirado.")
    if not permitido(chave,request.state.perfil["permissoes"]):
        raise erro
    rows = supa(TABELA,params={"id":"eq."+chave,"select":"conteudo,mime",
                              "expira_em":"gt."+datetime.now(timezone.utc).isoformat()})
    if not rows:
        raise erro
    try:
        dados = cifra().decrypt(rows[0]["conteudo"].encode())
        _,mime = formato(dados)
    except (InvalidToken,ValueError):
        raise erro from None
    return Response(content=dados,media_type=mime,headers={
        "Cache-Control":"private, no-store","X-Content-Type-Options":"nosniff"})


def registrar_resposta(db,evento,arquivo,original):
    audio = processar(arquivo)
    try:
        db.table("zenvia_respostas_manuais").update({"texto":original.removesuffix("[Áudio recebido]")+audio["texto"],
            "audio_id":audio["audio_id"]}).eq("id",evento).execute()
    except Exception as exc:
        log.warning("Falha ao registrar áudio no histórico (%s)",type(exc).__name__)
