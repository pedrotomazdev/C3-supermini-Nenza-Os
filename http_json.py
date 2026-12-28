def enviar_requisicao(endereco, requisicao, status_sucesso=(200,), aceitar_sem_corpo=False):
    import socket

    conexao = socket.socket()
    try:
        conexao.settimeout(3)
        conexao.connect(endereco)
        status, corpo = ler_corpo(conexao, requisicao, status_sucesso, aceitar_sem_corpo)
    finally:
        conexao.close()
    if isinstance(corpo, bytearray):
        corpo = bytes(corpo)
    return status, corpo


def consultar_api(endereco, requisicao):
    import json

    _, corpo = enviar_requisicao(endereco, requisicao)
    return json.loads(corpo)


def ler_corpo(conexao, requisicao, status_sucesso, aceitar_sem_corpo):
    status = ler_status(conexao, requisicao)
    if status not in status_sucesso:
        raise ValueError("Resposta HTTP: {}".format(status))
    if aceitar_sem_corpo and status == 204:
        return status, b""
    tamanho, em_blocos = ler_campos(conexao)
    if aceitar_sem_corpo and not em_blocos and tamanho in (None, 0):
        return status, b""
    return status, ler_conteudo(conexao, tamanho, em_blocos)


def ler_linha(conexao, limite):
    linha = conexao.readline(limite)
    if not linha or not linha.endswith(b"\r\n"):
        raise ValueError("Linha HTTP incompleta ou grande demais")
    return linha


def ler_conteudo(conexao, tamanho, em_blocos, limite=16_384):
    if em_blocos:
        corpo = bytearray()
        while True:
            cabecalho = ler_linha(conexao, 128)
            tamanho_bloco = int(cabecalho.split(b";", 1)[0].strip(), 16)
            if tamanho_bloco == 0:
                return corpo
            if tamanho_bloco < 0 or len(corpo) + tamanho_bloco > limite:
                raise ValueError("Resposta grande demais")
            bloco = conexao.read(tamanho_bloco)
            if not bloco or len(bloco) != tamanho_bloco or conexao.read(2) != b"\r\n":
                raise ValueError("Bloco HTTP incompleto")
            corpo.extend(bloco)
            del bloco

    if tamanho is None:
        corpo = bytearray()
        while True:
            restante = limite - len(corpo)
            bloco = conexao.read(min(512, restante + 1))
            if not bloco:
                break
            if len(bloco) > restante:
                raise ValueError("Resposta grande demais")
            corpo.extend(bloco)
        if not corpo:
            raise ValueError("Resposta sem corpo")
        return corpo

    if tamanho <= 0:
        raise ValueError("Content-Length invalido: {}".format(tamanho))
    if tamanho > limite:
        raise ValueError("Resposta grande demais")
    corpo = conexao.read(tamanho)
    if not corpo or len(corpo) != tamanho:
        raise ValueError("Resposta incompleta")
    return corpo


def ler_status(conexao, requisicao):
    if conexao.write(requisicao) != len(requisicao):
        raise OSError("Requisicao HTTP incompleta")
    status = ler_linha(conexao, 256).split()
    if (len(status) < 2 or status[0] not in (b"HTTP/1.0", b"HTTP/1.1")
            or len(status[1]) != 3 or not status[1].isdigit()):
        raise ValueError("Resposta HTTP invalida")
    codigo = int(status[1])
    if not 100 <= codigo <= 599:
        raise ValueError("Status HTTP invalido")
    return codigo


def ler_campos(conexao):
    tamanho = None
    em_blocos = False
    for _ in range(64):
        linha = ler_linha(conexao, 512)
        if linha == b"\r\n":
            return tamanho, em_blocos
        nome, separador, valor = linha.partition(b":")
        if not separador:
            raise ValueError("Cabecalho HTTP invalido")
        if nome.lower() == b"content-length":
            tamanho = int(valor)
        elif nome.lower() == b"transfer-encoding":
            em_blocos = b"chunked" in valor.lower()

    raise ValueError("Cabecalho HTTP grande demais")
