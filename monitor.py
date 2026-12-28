from time import sleep_ms, ticks_add, ticks_diff, ticks_ms
from config import (
    AMOSTRAS, ATUALIZACAO_MS, DIAGNOSTICO_MEMORIA,
    INDICE_GRAFICOS_METEOROLOGIA,
)
from http_json import consultar_api, enviar_requisicao

if DIAGNOSTICO_MEMORIA:
    from diagnostico import medir_memoria


INTERVALO_METEOROLOGIA_MS = 60_000
estado = ("CONECTANDO", None)
revisao_poll_alertas = 0
acao_pc = (None, "")
alerta_atual = None
estado_alerta = None
_confirmacao_alerta_pendente = None
_ids_alertas_anunciados = set()


def solicitar_confirmacao_alerta():
    global _confirmacao_alerta_pendente, estado_alerta

    if alerta_atual is not None and estado_alerta != "confirmando":
        _confirmacao_alerta_pendente = alerta_atual["id"]
        estado_alerta = "confirmando"


def consultar_alertas(endereco, host_porta, token):
    global alerta_atual, estado_alerta

    requisicao = (
        "GET /api/alertas/pendentes HTTP/1.0\r\nHost: {}\r\n"
        "Authorization: Bearer {}\r\nConnection: close\r\n\r\n"
    ).format(host_porta, token).encode()
    dados = consultar_api(endereco, requisicao)
    alertas = dados.get("alertas", dados) if isinstance(dados, dict) else dados
    if not isinstance(alertas, (list, tuple)):
        raise ValueError("Lista de alertas invalida")

    ids_pendentes = set()
    alertas_validos = []
    caracteres_id = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-"
    for alerta in alertas:
        if not isinstance(alerta, dict):
            raise ValueError("Alerta invalido")
        identificador = alerta.get("id")
        if (isinstance(identificador, bool)
                or not isinstance(identificador, (str, int))):
            raise ValueError("ID de alerta invalido")
        id_texto = str(identificador)
        if not id_texto or any(caractere not in caracteres_id for caractere in id_texto):
            raise ValueError("ID de alerta invalido")
        titulo = alerta.get("titulo")
        mensagem = alerta.get("mensagem")
        urgencia = alerta.get("urgencia")
        if not all(isinstance(valor, str) for valor in (titulo, mensagem, urgencia)):
            raise ValueError("Campos do alerta invalidos")
        alertas_validos.append({
            "id": identificador,
            "titulo": titulo,
            "mensagem": mensagem,
            "urgencia": urgencia,
        })
        ids_pendentes.add(identificador)

    _ids_alertas_anunciados.intersection_update(ids_pendentes)
    if alerta_atual is not None and alerta_atual["id"] not in ids_pendentes:
        alerta_atual = None
        estado_alerta = None

    if alerta_atual is None:
        for alerta in alertas_validos:
            if alerta["id"] not in _ids_alertas_anunciados:
                _ids_alertas_anunciados.add(alerta["id"])
                alerta_atual = alerta
                estado_alerta = "novo"
                break


def processar_confirmacao_alerta(endereco, host_porta, token):
    global _confirmacao_alerta_pendente, alerta_atual, estado_alerta

    identificador = _confirmacao_alerta_pendente
    if identificador is None:
        return
    _confirmacao_alerta_pendente = None
    try:
        import json

        corpo = json.dumps({"origem": "esp32"}).encode()
        requisicao = (
            "POST /api/alertas/{}/ack HTTP/1.0\r\nHost: {}\r\n"
            "Authorization: Bearer {}\r\nContent-Type: application/json\r\n"
            "Content-Length: {}\r\nConnection: close\r\n\r\n"
        ).format(identificador, host_porta, token, len(corpo)).encode() + corpo
        enviar_requisicao(endereco, requisicao, range(200, 300), aceitar_sem_corpo=True)
    except (OSError, RuntimeError, ValueError, TypeError, AttributeError,
            OverflowError, MemoryError) as erro:
        if alerta_atual is not None and alerta_atual["id"] == identificador:
            estado_alerta = "falha"
        print("[ALERTAS][ACK]", erro)
    else:
        if alerta_atual is not None and alerta_atual["id"] == identificador:
            alerta_atual = None
            estado_alerta = None


def wifi_conectado(wifi):
    if wifi is None:
        return False
    try:
        return bool(wifi.isconnected())
    except (OSError, RuntimeError):
        return False

def amostra_graficos(api):
    def numero(valor):
        try:
            valor = float(str(valor).strip().rstrip("%").rstrip("Cc").rstrip("\u00b0"))
        except (TypeError, ValueError, OverflowError):
            return None
        return valor if -1e9 <= valor <= 1e9 else None

    gpu = api.get("gpu") or {}
    gpu_dispositivos = [gpu.get("primary")]
    secundarios = gpu.get("gpus")
    if isinstance(secundarios, (list, tuple)):
        gpu_dispositivos.extend(secundarios)

    def primeira_medida_gpu(chave):
        for dispositivo in gpu_dispositivos:
            if isinstance(dispositivo, dict):
                valor = numero(dispositivo.get(chave))
                if valor is not None:
                    return valor
        return None

    android = api.get("android") or {}
    bateria = android.get("battery") or {}
    disco = android.get("disk") or {}
    return (
        numero((api.get("latency") or {}).get("networkPingMs")),
        numero((api.get("cpu") or {}).get("temperature")),
        numero((api.get("memory") or {}).get("usagePercent")),
        primeira_medida_gpu("temperatureC"),
        primeira_medida_gpu("utilizationPercent"),
        numero((api.get("wifi") or {}).get("signalPercent")),
        numero(bateria.get("percentage")),
        numero(disco.get("usagePercent")),
    )


def processar_acao_pc(wifi, host, token):
    global acao_pc
    comando, _ = acao_pc
    if comando is None:
        return
    import socket
    resultado = "SEM CONFIG PC"
    if host and token:
        resultado = "SEM WIFI"
        if wifi_conectado(wifi):
            try:
                endereco = socket.getaddrinfo(host, 8085)[0][-1]
                requisicao = (
                    "POST /nenzabuddy/commands/{} HTTP/1.0\r\nHost: {}:8085\r\n"
                    "Authorization: Bearer {}\r\nContent-Length: 0\r\n"
                    "Connection: close\r\n\r\n"
                ).format(comando, host, token).encode()
                resposta = consultar_api(endereco, requisicao)
                print("NenzaBuddy:", resposta.get("message", "OK"))
                resultado = "COMANDO OK"
            except (OSError, ValueError, TypeError, AttributeError, MemoryError) as erro:
                print("NenzaBuddy:", erro)
                resultado = "FALHA NO COMANDO"
    acao_pc = (None, resultado)

def monitorar_servidor(wifi=None):
    global estado, revisao_poll_alertas

    import gc
    import network
    import socket
    import secrets

    ssid = secrets.WIFI_SSID
    senha = secrets.WIFI_PASSWORD
    api_url = secrets.API_URL
    host_pc = getattr(secrets, "NENZA_HOST", "")
    token = getattr(secrets, "NENZA_TOKEN", "")
    print("[CONFIG] Credenciais carregadas de secrets.py")
    host_porta, rota = api_url[len("http://"):].split("/", 1)
    host, _, porta = host_porta.partition(":")
    requisicao = (
        "GET /{} HTTP/1.0\r\nHost: {}\r\nConnection: close\r\n\r\n"
        .format(rota, host_porta).encode()
    )
    telas = None
    proxima_sincronizacao = ticks_ms()
    proximo_poll_alertas = ticks_ms()
    proximo_poll_meteorologia = ticks_ms()
    if not token:
        print("[ALERTAS] NENZA_TOKEN ausente; polling desativado")

    while True:
        etapa = "Wi-Fi"
        try:
            if wifi is None:
                wifi = network.WLAN(network.STA_IF)
            if not wifi.active():
                wifi.active(True)
            if not wifi_conectado(wifi):
                estado = ("SEM WIFI" if telas else "CONECTANDO", telas)
                try:
                    status_wifi = wifi.status()
                except (OSError, RuntimeError):
                    status_wifi = None
                # Use a constante do driver: builds ESP32 retornam valores
                # diferentes para STAT_CONNECTING (ex.: 1 ou 1001).
                if status_wifi != getattr(network, "STAT_CONNECTING", 1):
                    # Limpa o estado anterior do driver; sem isso o connect
                    # repetido falha com "Wifi Internal State Error".
                    try:
                        wifi.disconnect()
                    except (OSError, RuntimeError):
                        pass
                    sleep_ms(300)
                    # "WiFi Out of Memory" costuma vir de heap fragmentado:
                    # libera o lixo antes de pedir a conexao ao driver.
                    gc.collect()
                    if DIAGNOSTICO_MEMORIA:
                        medir_memoria("Antes de conectar Wi-Fi", coletar=False)
                    wifi.connect(ssid, senha)
                inicio = ticks_ms()
                while not wifi_conectado(wifi) and ticks_diff(ticks_ms(), inicio) < 12_000:
                    sleep_ms(250)
                if not wifi_conectado(wifi):
                    try:
                        status_wifi = wifi.status()
                    except (OSError, RuntimeError):
                        status_wifi = "indisponivel"
                    raise OSError("Wi-Fi indisponivel (status {})".format(status_wifi))
                print("[WIFI] Conectado", wifi.ifconfig()[0])
                if DIAGNOSTICO_MEMORIA:
                    medir_memoria("Wi-Fi conectado", coletar=False)

            etapa = "DNS NenzaHub"
            endereco = socket.getaddrinfo(host, int(porta or "80"))[0][-1]
            etapa = "API NenzaHub"
            estado, amostra = ler_snapshot(endereco, requisicao)
            telas = estado[1]
            if DIAGNOSTICO_MEMORIA:
                medir_memoria("API local", coletar=False)
        except (OSError, RuntimeError, ValueError, TypeError, AttributeError, OverflowError, MemoryError) as erro:
            if DIAGNOSTICO_MEMORIA and etapa == "Wi-Fi":
                medir_memoria("Falha Wi-Fi", coletar=False)
            conectado = wifi_conectado(wifi)
            estado = ("API FALHOU" if conectado else "SEM WIFI", telas)
            print("[NENZAHUB][{}]".format(etapa), erro)
            amostra = (None,) * 8

        registrar_amostra(amostra)

        if proxima_sincronizacao is not None and ticks_diff(ticks_ms(), proxima_sincronizacao) >= 0:
            proxima_sincronizacao = ticks_add(ticks_ms(), 60_000)
            if wifi_conectado(wifi):
                try:
                    import ntptime
                    ntptime.settime()
                except ImportError:
                    proxima_sincronizacao = None
                    print("[RELOGIO] Modulo ntptime indisponivel")
                except (OSError, ValueError, OverflowError, MemoryError) as erro:
                    print("[RELOGIO] Falha NTP:", erro)
                else:
                    proxima_sincronizacao = ticks_add(ticks_ms(), 3_600_000)
        prazo = ticks_add(ticks_ms(), ATUALIZACAO_MS)
        while ticks_diff(prazo, ticks_ms()) > 0:
            processar_acao_pc(wifi, host_pc, token)
            if _confirmacao_alerta_pendente is not None:
                processar_confirmacao_alerta(endereco, host_porta, token)
            if ticks_diff(ticks_ms(), proximo_poll_meteorologia) >= 0:
                proximo_poll_meteorologia = ticks_add(
                    ticks_ms(), INTERVALO_METEOROLOGIA_MS
                )
                if wifi_conectado(wifi):
                    try:
                        endereco_meteorologia = socket.getaddrinfo(host, 8084)[0][-1]
                        host_meteorologia = "{}:8084".format(host)
                        consultar_historico_meteorologia(
                            endereco_meteorologia, host_meteorologia
                        )
                    except (OSError, RuntimeError, ValueError, TypeError,
                            AttributeError, OverflowError, MemoryError) as erro:
                        print("[METEO][POLL]", erro)
            if ticks_diff(ticks_ms(), proximo_poll_alertas) >= 0:
                proximo_poll_alertas = ticks_add(ticks_ms(), 20_000)
                if token and wifi_conectado(wifi):
                    try:
                        consultar_alertas(endereco, host_porta, token)
                    except (OSError, RuntimeError, ValueError, TypeError,
                            AttributeError, OverflowError, MemoryError) as erro:
                        print("[ALERTAS][POLL]", erro)
                revisao_poll_alertas += 1
            sleep_ms(50)


def atualizar_servidor(wifi=None):
    global estado

    try:
        monitorar_servidor(wifi)
    except Exception as erro:
        estado = ("ERRO REDE", estado[1])
        print("Monitor:", erro)

def medida(valor, unidade=""):
    if valor is None or valor == "":
        return "--"
    return str(valor).replace("\u00b0", "") + unidade


def duracao(segundos):
    if segundos is None:
        return "--"
    minutos = int(segundos) // 60
    return "{}d {:02d}h {:02d}m".format(minutos // 1440, minutos // 60 % 24, minutos % 60)


def barra(valor):
    try:
        percentual = float(str(valor).rstrip("%"))
        if -1e9 <= percentual <= 1e9:
            return max(0, min(100, percentual))
    except (ValueError, TypeError, OverflowError):
        return None


def preparar_telas(api):
    status = api.get("status")
    if not isinstance(status, str):
        raise ValueError("Resposta sem status")
    latencia = api.get("latency") or {}
    uptime = api.get("uptime") or {}
    memoria = api.get("memory") or {}
    cpu = api.get("cpu") or {}
    termica = api.get("thermal") or {}
    wifi = api.get("wifi") or {}
    android = api.get("android") or {}
    bateria = android.get("battery") or {}
    disco = android.get("disk") or {}
    ram_pct = memoria.get("usagePercent")
    sinal = wifi.get("signalPercent")
    carga = bateria.get("percentage")
    disco_pct = disco.get("usagePercent")
    tomada = bateria.get("plugged")
    tomada_texto = "--"
    if tomada is not None:
        tomada_texto = "NAO" if tomada == "UNPLUGGED" else "SIM"

    return (
        (("Status: " + status.upper(), "Ping: " + medida(latencia.get("networkPingMs"), " ms"),
          "Up: " + duracao(uptime.get("systemSeconds"))), None),
        (("Nucleos: " + medida(cpu.get("cores")), "CPU: " + medida(cpu.get("temperature")),
          "Media: " + medida(termica.get("averageTemp"), "C")), None),
        (("Uso: " + medida(ram_pct, "%"), "Usada: " + medida(memoria.get("usedMB"), " MB"),
          "Total: " + medida(memoria.get("totalMB"), " MB")), barra(ram_pct)),
        ((medida(wifi.get("ip")), "Sinal: " + medida(sinal, "%"),
          "Link: " + medida(wifi.get("linkSpeedMbps"), " Mbps")), barra(sinal)),
        (("Carga: " + medida(carga, "%"), "Temp: " + medida(bateria.get("temperature"), "C"),
          "Tomada: " + tomada_texto), barra(carga)),
        (("Uso: " + medida(disco_pct), "Usado: " + medida(disco.get("used")),
          "Livre: " + medida(disco.get("available"))), barra(disco_pct)),
    )

historico = [None] * AMOSTRAS
revisao_historico = 0
historico_meteorologia = ()
revisao_meteorologia = 0
trava_historico = None


def registrar_amostra(amostra):
    global revisao_historico

    with trava_historico:
        historico[revisao_historico % AMOSTRAS] = amostra
        revisao_historico += 1


def copiar_metrica(metrica, destino):
    if trava_historico is None:
        return 0, 0
    # A trava protege a copia da serie, sem abranger operacoes no OLED.
    with trava_historico:
        if metrica >= INDICE_GRAFICOS_METEOROLOGIA:
            revisao = revisao_meteorologia
            quantidade = min(len(historico_meteorologia), AMOSTRAS)
            inicio = len(historico_meteorologia) - quantidade
            for indice in range(quantidade):
                destino[indice] = historico_meteorologia[inicio + indice][
                    metrica - INDICE_GRAFICOS_METEOROLOGIA
                ]
            return revisao, quantidade
        revisao = revisao_historico
        quantidade = min(revisao, AMOSTRAS)
        primeiro = revisao - quantidade
        for indice in range(quantidade):
            destino[indice] = historico[(primeiro + indice) % AMOSTRAS][metrica]
    return revisao, quantidade


def ultima_amostra():
    if trava_historico is not None:
        with trava_historico:
            if revisao_historico:
                return revisao_historico, historico[(revisao_historico - 1) % AMOSTRAS]
    return 0, (None,) * 8


def ultima_meteorologia():
    if trava_historico is not None:
        with trava_historico:
            amostra = historico_meteorologia[-1] if historico_meteorologia else None
            return revisao_meteorologia, amostra
    return 0, None


def revisao_grafico(metrica):
    return (
        revisao_meteorologia
        if metrica >= INDICE_GRAFICOS_METEOROLOGIA else revisao_historico
    )


def numero_meteorologia(valor, limite=1e9):
    if valor is None or isinstance(valor, bool):
        return None
    try:
        valor = float(valor)
    except (TypeError, ValueError, OverflowError):
        return None
    return valor if -limite <= valor <= limite else None


def consultar_historico_meteorologia(endereco, host_porta):
    global historico_meteorologia, revisao_meteorologia

    requisicao = (
        "GET /api/meteorologia/historico/ultima-hora HTTP/1.0\r\nHost: {}\r\n"
        "Connection: close\r\n\r\n"
    ).format(host_porta).encode()
    dados = consultar_api(endereco, requisicao)
    if not isinstance(dados, dict):
        raise ValueError("Historico meteorologico invalido")
    buckets = dados.get("buckets")
    if not isinstance(buckets, (list, tuple)):
        raise ValueError("Historico sem buckets")
    fim = numero_meteorologia(dados.get("end"), 1e15)
    if fim is None:
        raise ValueError("Historico sem horario final")

    corte = fim - 3_600_000
    pontos = []
    for bucket in buckets:
        if not isinstance(bucket, dict):
            raise ValueError("Bucket meteorologico invalido")
        timestamp = numero_meteorologia(bucket.get("timestamp"), 1e15)
        if timestamp is None:
            raise ValueError("Bucket sem timestamp")
        if timestamp >= corte:
            pontos.append((
                timestamp,
                numero_meteorologia(bucket.get("temperature_c")),
                numero_meteorologia(bucket.get("pressure_hpa")),
            ))
    pontos.sort(key=lambda ponto: ponto[0])
    amostras = tuple((ponto[1], ponto[2]) for ponto in pontos[-AMOSTRAS:])

    with trava_historico:
        if amostras != historico_meteorologia:
            historico_meteorologia = amostras
            revisao_meteorologia += 1


def ler_snapshot(endereco, requisicao):
    api = consultar_api(endereco, requisicao)
    telas = preparar_telas(api)
    conexao = "LIVE" if api["status"].lower() == "ok" else "ALERTA"
    return (conexao, telas), amostra_graficos(api)
