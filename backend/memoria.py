"""Último pedido validado de cada tipo. Nunca enviado ao classificador."""
from datetime import datetime, timedelta
import re
from laura_negociacao import normalizar, BR


def chave(canal, remetente, telefone, cliente):
    from zenvia_chatbot import digest
    return digest("memoria-v1", remetente, telefone, canal["empresa"],
                  canal["empreendimento"], canal["centro"], cliente)


def recentes(estado, agora):
    validos = {}
    for tipo, dado in estado.get("memoria", {}).items():
        try:
            if tipo in ("boleto", "consulta", "proposta") and (
                    agora - timedelta(days=30) < datetime.fromisoformat(dado["quando"]) <= agora):
                validos[tipo] = dado
        except (ValueError, TypeError, KeyError):
            continue
    return validos


def pedido(entrada):
    t = normalizar(entrada)
    if re.search(r"\b(minha proposta|a proposta|meu acordo|minha renegociacao|pedido de negociacao)\b", t):
        return "proposta"
    if re.search(r"\b(ultimo boleto|boleto anterior|boleto de ontem)\b", t):
        return "boleto"
    if re.search(r"\b(ultimo atendimento|atendimento anterior|meu pedido|meu chamado|algum retorno|"
                 r"tiveram retorno|tem retorno|ficou pendente|onde paramos|ja verificaram|"
                 r"conseguiram verificar|conversamos ontem|me deram retorno|alguma novidade)\b", t):
        return "recente"


def registrar(estado, novo, canal, remetente, telefone, agora):
    itens = recentes(estado, agora)
    conversa = novo["atendimento"]
    fluxo = novo.get("negociacao") or {}
    anterior = estado.get("negociacao") or {}
    boleto = estado.get("segunda_via") or {}
    tipo = cliente = None
    if fluxo.get("etapa") == "proposta" and anterior.get("etapa") == "cpf":
        tipo, cliente = "consulta", fluxo["cliente"]
    elif (anterior.get("etapa") == "confirmar" and conversa.get("negociacao", {}).get("confirmada")
          and conversa["status"] == "aguardando"):
        tipo, cliente = "proposta", anterior["cliente"]
    elif boleto.get("etapa") == "escolha" and novo.get("boleto_aceito"):
        tipo, cliente = "boleto", boleto["cliente"]
    if tipo:
        registro = {"quando": agora.isoformat(), "titular": chave(canal, remetente, telefone, cliente)}
        if tipo == "proposta":
            dados = conversa["negociacao"]
            registro.update(proposta=dados["proposta"], data=dados["data"])
        itens[tipo] = registro
    if itens:
        novo["memoria"] = itens


def retomar(estado, conversa, entrada, canal, agora, validar):
    from zenvia_chatbot import confirmar_titular
    passo = estado.get("retorno")
    def humano():
        conversa.update(status="aguardando", motivo="Retorno · conferir solicitação anterior")
        return None, "Vou chamar a equipe para conferir seu pedido. Não consigo confirmar a situação por aqui."
    if not passo:
        return {"tipo": pedido(entrada), "limite": (agora + timedelta(minutes=10)).isoformat()}, (
            "Para consultar um atendimento anterior, envie somente o CPF do titular por escrito. "
            "Vou conferir se este WhatsApp está no cadastro. Se preferir, digite ATENDENTE.")
    if normalizar(entrada) in ("cancelar", "sair", "parar"):
        return None, "Tudo bem, cancelei a consulta. Como posso ajudar?"
    if agora >= datetime.fromisoformat(passo["limite"]):
        return humano()
    cpf = re.sub(r"[. -]", "", entrada.strip())
    if not re.fullmatch("[0-9]{11}", cpf):
        erros = passo.get("erros", 0) + 1
        if erros >= 3:
            return humano()
        return {**passo, "erros": erros}, "Envie os 11 números do CPF, com ou sem pontuação, ou digite ATENDENTE."
    validar(conversa["remetente"], canal)
    titular = confirmar_titular(cpf, conversa["telefone"])
    if not titular:
        return humano()
    marca = chave(canal, conversa["remetente"], conversa["telefone"], titular[0])
    candidatos = [(datetime.fromisoformat(d["quando"]), tipo, d) for tipo, d in recentes(estado, agora).items()
                  if d["titular"] == marca and passo["tipo"] in ("recente", tipo)]
    if not candidatos:
        return humano()
    instante, tipo, dado = max(candidatos)
    dia = instante.astimezone(BR).strftime("%d/%m/%Y")
    if tipo == "proposta":
        conversa.update(status="aguardando", motivo=f"Retorno da proposta de {dia} · conferir decisão")
        conversa["proposta_anterior"] = {"proposta": dado["proposta"], "data": dado["data"], "dia": dia}
        return None, (f"Em {dia}, você confirmou uma proposta para análise do Financeiro. "
                      "Vou pedir à equipe que confira a resposta. Ainda não consigo confirmar a decisão por aqui.")
    if tipo == "boleto":
        return "confirmar_boleto", f"Em {dia}, você pediu uma segunda via. Quer consultar os boletos disponíveis agora?"
    return "confirmar_negociacao", (f"Em {dia}, você consultou parcelas em atraso. "
                                    "Quer atualizar a consulta para conversar sobre uma proposta?")
