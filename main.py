


def _preparar_wifi():
    # O ESP-IDF precisa reservar seus buffers antes das alocacoes da
    # interface e da pilha da thread de rede.
    try:
        from network import STA_IF, WLAN

        wifi = WLAN(STA_IF)
        wifi.active(True)
        return wifi
    except (ImportError, OSError, RuntimeError, MemoryError) as erro:
        print("[WIFI] Inicializacao:", erro)

        return None


from time import sleep_ms as _sleep_ms
from machine import Pin, SoftI2C
i2c = SoftI2C(sda=Pin(7), scl=Pin(6), freq=100_000)
print("TESTER TESTER tester", [hex(x) for x in i2c.scan()])

wifi_boot = None
_monitor_pronto = False
_monitor_lock = None
_monitor_thread_started = False
_monitor_thread_error = None


def _aguardar_monitor_pronto():
    while not _monitor_pronto:
        _sleep_ms(100)
    monitor.trava_historico = _monitor_lock
    monitor.atualizar_servidor(wifi_boot)


if __name__ == "__main__":
    try:
        import _thread
        _monitor_lock = _thread.allocate_lock()
        _thread.start_new_thread(_aguardar_monitor_pronto, ())
        _monitor_thread_started = True
    except Exception as erro:
        _monitor_thread_error = erro
    wifi_boot = _preparar_wifi()

from config import DIAGNOSTICO_INTERFACE, DIAGNOSTICO_MEMORIA

if DIAGNOSTICO_MEMORIA:
    from diagnostico import medir_memoria
    medir_memoria("Inicializacao", flash=True)
if DIAGNOSTICO_INTERFACE:
    from diagnostico import DiagnosticoInterface

from machine import Pin, SoftI2C
from ssd1306 import SSD1306_I2C
from time import sleep_ms, ticks_add, ticks_diff, ticks_ms, time
from config import (
    AMOSTRAS, GRAFICOS, INATIVIDADE_MS, OPCOES_DEEP_SLEEP_S,
    OPCOES_INTERVALO_ALERTAS_S,
    POMODORO_MS, TITULOS,
    QUADRO_MS, GPIO_BOTOES, GPIO_CONFIRMAR, GPIO_ENCODER,
    TRANSICOES_ENCODER,
    GPIO_BUZZER, VOLUME_BUZZER,
    GPIO_LED_RGB, LED_RGB_ATIVO_BAIXO, LED_RGB_WS2812, BRILHO_LED_RGB,
    GPIO_I2C_SDA, GPIO_I2C_SCL, I2C_FREQ, I2C_TIMEOUT_US,
    OLED_LARGURA, OLED_ALTURA, OLED_ENDERECO,
)
from animacoes import (
    CICLO_DESCANSO_MS, CICLO_DVD_MS, DVD_DESCANSO_MS,
    desenhar_hiperespaco, desenhar_nenza_dvd,
)
from movimento import Movimento, Transicao, ease_in_out, mola
from perifericos import (
    Botao, Buzzer, Encoder, ler_config, salvar_config,
)
from telas import (
    CONFIG_ROTACAO, CONFIG_VOLUME, CONFIG_BRILHO_LED, CONFIG_DEEP_SLEEP,
    CONFIG_INTERVALO_ALERTAS, CONFIG_VOLTAR,
    ACOES_FAVORITAS, MENU, PASSO_CARROSSEL,
    desenhar_acao, desenhar_brilho_led, desenhar_deep_sleep,
    desenhar_intervalo_alertas, desenhar_foco,
    desenhar_grafico,
    desenhar_alerta, desenhar_menu, desenhar_painel, desenhar_tela, desenhar_volume,
    quebrar_mensagem_alerta,
)
import monitor

if DIAGNOSTICO_MEMORIA:
    medir_memoria("Modulos carregados")

LED_STATUS = {
    "LIVE": ((0, 255, 0), None),
    "ALERTA": ((255, 180, 0), 1200),
    "CONECTANDO": ((0, 120, 255), 1000),
    "SEM WIFI": ((255, 0, 0), 300),
    "API FALHOU": ((220, 0, 255), 700),
    "ERRO REDE": ((0, 220, 255), 400),
}


def inicializar_led_rgb():
    if not GPIO_LED_RGB:
        return None
    if LED_RGB_WS2812:
        try:
            import neopixel
            return neopixel.NeoPixel(Pin(GPIO_LED_RGB[0], Pin.OUT), 1)
        except (ImportError, OSError, RuntimeError, ValueError) as erro:
            print("[LED] NeoPixel indisponivel:", erro)
    valor_inicial = 1 if LED_RGB_ATIVO_BAIXO else 0
    return tuple(Pin(gpio, Pin.OUT, value=valor_inicial) for gpio in GPIO_LED_RGB)


def atualizar_led_rgb(leds, aceso, cor, brilho):
    if leds is None:
        return
    if hasattr(leds, "write"):
        componente = tuple(max(0, min(255, valor * brilho // 100)) for valor in cor)
        leds[0] = tuple(componente[indice] if aceso and componente[indice] else 0
                        for indice in range(3))
        leds.write()
        return
    led_invertido = int(LED_RGB_ATIVO_BAIXO)
    for led, componente in zip(leds, cor):
        ligado = aceso and componente > 0
        led.value(1 - int(ligado) if led_invertido else int(ligado))


def acordou_por_temporizador():
    import machine

    try:
        reset_cause = getattr(machine, "reset_cause", None)
        deepsleep_reset = getattr(machine, "DEEPSLEEP_RESET", None)
        if not callable(reset_cause) or deepsleep_reset is None:
            raise RuntimeError("reset_cause indisponivel")
        if reset_cause() != deepsleep_reset:
            return False
        wake_reason = getattr(machine, "wake_reason", None)
        rtc_wake = getattr(machine, "RTC_WAKE", None)
        if callable(wake_reason) and rtc_wake is not None:
            return wake_reason() == rtc_wake
        wake_pins = getattr(machine, "wake_pins", None)
        if callable(wake_pins):
            pinos = wake_pins()
            if not isinstance(pinos, (tuple, list)):
                raise RuntimeError("wake_pins retornou um valor invalido")
            return not pinos
        raise RuntimeError("wake_reason/wake_pins indisponiveis")
    except (AttributeError, OSError, RuntimeError) as erro:
        print("[ENERGIA] Wake por temporizador indisponivel:", erro)
        return False


def entrar_em_deep_sleep(
    oled, oled_pronto, leds_rgb, buzzer, botoes, wifi, intervalo_alertas_s,
):
    import esp32
    import machine
    from machine import deepsleep

    tem_motivo_wake = (
        callable(getattr(machine, "wake_reason", None))
        and getattr(machine, "RTC_WAKE", None) is not None
    )
    tem_pinos_wake = callable(getattr(machine, "wake_pins", None))
    if intervalo_alertas_s and not (tem_motivo_wake or tem_pinos_wake):
        raise RuntimeError("wake_reason/wake_pins necessarios para consultas temporizadas")
    esp32.wake_on_gpio(
        pins=tuple(botao.pin for botao in botoes[:len(GPIO_BOTOES)]),
        level=esp32.WAKEUP_ALL_LOW,
    )
    try:
        buzzer.desligar()
    except (OSError, RuntimeError, ValueError) as erro:
        print("[ENERGIA][BUZZER]", erro)
    try:
        atualizar_led_rgb(leds_rgb, False, (0, 0, 0), 0)
    except (OSError, RuntimeError, ValueError) as erro:
        print("[ENERGIA][LED]", erro)
    if oled_pronto:
        try:
            oled.poweroff()
        except (OSError, RuntimeError, ValueError) as erro:
            print("[ENERGIA][OLED]", erro)
    if wifi is not None:
        try:
            wifi.active(False)
        except (OSError, RuntimeError) as erro:
            print("[ENERGIA][WIFI]", erro)
    try:
        if intervalo_alertas_s:
            deepsleep(intervalo_alertas_s * 1000)
        else:
            deepsleep()
    except (OSError, RuntimeError, ValueError) as erro:
        if oled_pronto:
            try:
                oled.poweron()
            except (OSError, RuntimeError, ValueError) as erro_oled:
                print("[ENERGIA][OLED]", erro_oled)
        raise
    if oled_pronto:
        try:
            oled.poweron()
        except (OSError, RuntimeError, ValueError) as erro:
            print("[ENERGIA][OLED]", erro)
    raise RuntimeError("machine.deepsleep retornou sem reiniciar")


def main(wifi=None):
    _executar_interface(wifi)


def _executar_interface(wifi=None):
    global _monitor_pronto

    timer_wake = acordou_por_temporizador()
    from esp32 import NVS

    leds_rgb = inicializar_led_rgb()
    buzzer = Buzzer(GPIO_BUZZER, VOLUME_BUZZER)
    if not timer_wake:
        buzzer.tocar(Buzzer.SOM_INICIAL, ticks_ms())
    i2c = SoftI2C(sda=Pin(GPIO_I2C_SDA), scl=Pin(GPIO_I2C_SCL), freq=I2C_FREQ, timeout=I2C_TIMEOUT_US)
    ultimo_clique = ticks_ms()

    oled = SSD1306_I2C(OLED_LARGURA, OLED_ALTURA, i2c, addr=OLED_ENDERECO, inicializar=False)
    try:
        nvs = NVS("nenza_menu")
    except OSError as erro:
        print("[CONFIG] NVS indisponivel:", erro)
        nvs = None
    rotacao = ler_config(nvs, "rotacao", 0, 1)
    volume_buzzer = ler_config(nvs, "volume", VOLUME_BUZZER, 100)
    brilho_led_rgb = ler_config(nvs, "brilho_led", BRILHO_LED_RGB, 100)
    deep_sleep_indice = ler_config(
        nvs, "deep_sleep_idx", 0, len(OPCOES_DEEP_SLEEP_S) - 1
    )
    intervalo_alertas_indice = ler_config(
        nvs, "poll_sono", 2, len(OPCOES_INTERVALO_ALERTAS_S) - 1
    )
    buzzer.volume = volume_buzzer
    oled_pronto = False
    botoes = tuple(Botao(pino) for pino in GPIO_BOTOES)
    if GPIO_CONFIRMAR is not None:
        botoes += (Botao(GPIO_CONFIRMAR),)
    encoder = Encoder(GPIO_ENCODER, TRANSICOES_ENCODER) if GPIO_ENCODER is not None else None
    entradas = range(len(botoes) + int(encoder is not None))
    tecla_volta = "3" if GPIO_CONFIRMAR is not None else "2L"
    revisao_poll_alertas_inicial = monitor.revisao_poll_alertas
    retorno_ao_sono = (
        timer_wake
        and OPCOES_INTERVALO_ALERTAS_S[intervalo_alertas_indice] > 0
    )
    if not _monitor_thread_started:
        try:
            import gc
            import _thread
            gc.collect()
            monitor.trava_historico = _thread.allocate_lock()
            _thread.start_new_thread(monitor.atualizar_servidor, (wifi,))
        except Exception as erro:
            monitor.estado = ("ERRO REDE", None)
            print("Monitor:", _monitor_thread_error or erro)
    selecionado = 0
    anterior = ler_config(nvs, "favorito", 0, len(ACOES_FAVORITAS) + 1)
    padrao_favorito = 0 if anterior == 2 else anterior - int(anterior > 2)
    anterior = ler_config(nvs, "favorito_v2", padrao_favorito, len(ACOES_FAVORITAS))
    padrao_favorito = max(0, anterior - 1)
    favorito = ler_config(nvs, "favorito_v3", padrao_favorito, len(ACOES_FAVORITAS) - 1)
    acao_atalho = None
    acao_exibida = None
    no_menu = False
    painel = True
    inicio = False
    metrica = 0
    prazo_foco = None
    segundos_foco = None
    historico_exibido = None
    painel_exibido = None
    bateria_exibida = None
    meteorologia_exibida = None
    minuto_exibido = None
    valores_grafico = [None] * AMOSTRAS
    aviso_menu = None
    item_config = None
    editando = False
    editando_led = False
    editando_deep_sleep = False
    editando_intervalo_alertas = False
    deep_sleep_falhou = False
    exibido = None
    carrossel = Movimento()
    indice_carrossel = None
    tela_exibida = None
    transicao = Transicao(oled)
    progresso = Movimento()
    relevo = Movimento()
    estado_painel_exibido = None
    quadro_animado = False
    tela_bateria = TITULOS.index("BATERIA")
    redesenhar = True

    diagnostico = DiagnosticoInterface(ultimo_clique) if DIAGNOSTICO_INTERFACE else None
    envio_oled_pendente = False
    tentar_oled = None
    rotacao_exibida = rotacao if oled_pronto else None
    rodape_menu_exibido = None
    _monitor_pronto = True
    ultimo_diagnostico = ultimo_clique
    ultimo_quadro = ultimo_clique
    proximo_quadro = None
    descanso = False
    fase = 0
    inicio_pulso_led = ultimo_clique
    conexao_led_anterior = None
    servidor_conectado_anterior = None
    servidor_ja_conectou = False
    alerta_id_anterior = None
    linhas_alerta_atual = []
    alerta_scroll = 0
    alerta_tela_exibida = None
    cor_led_anterior = None
    brilho_led_anterior = -1
    nivel_led_anterior = brilho_led_rgb

    while True:
        agora = ticks_ms()
        buzzer.atualizar(agora)
        quadro_novo = False
        snapshot = monitor.estado
        conexao = snapshot[0]
        alerta = monitor.alerta_atual
        if alerta is not None:
            retorno_ao_sono = False
        id_alerta = alerta["id"] if alerta is not None else None
        estado_visual_alerta = monitor.estado_alerta
        chave_visual_alerta = (
            (id_alerta, estado_visual_alerta) if alerta is not None else None
        )
        if chave_visual_alerta != alerta_tela_exibida:
            redesenhar = True
        alerta_novo = id_alerta != alerta_id_anterior and alerta is not None
        if id_alerta != alerta_id_anterior:
            if alerta is not None:
                descanso = False
                ultimo_clique = agora
                linhas_alerta_atual = quebrar_mensagem_alerta(alerta["mensagem"])
                alerta_scroll = 0
            else:
                linhas_alerta_atual = []
                alerta_scroll = 0
            alerta_id_anterior = id_alerta
        resultado_pc = monitor.acao_pc
        servidor_conectado = conexao in ("LIVE", "ALERTA")
        if servidor_conectado:
            if servidor_conectado_anterior is False and servidor_ja_conectou:
                buzzer.tocar(Buzzer.OMNITRIX_ATIVADO, agora)
            servidor_ja_conectou = True
        elif servidor_conectado_anterior is True:
            buzzer.tocar(Buzzer.OMNITRIX_DESCARREGANDO, agora)
        servidor_conectado_anterior = servidor_conectado
        if alerta_novo:
            sons_alerta = {
                "info": Buzzer.ALERTA_INFO,
                "atencao": Buzzer.ALERTA_ATENCAO,
                "atrasado": Buzzer.ALERTA_ATRASADO,
                "critico": Buzzer.ALERTA_CRITICO,
            }
            som_alerta = sons_alerta.get(
                alerta["urgencia"].lower(), Buzzer.ALERTA_ATENCAO
            )
            if som_alerta:
                buzzer.tocar(som_alerta, agora)
        if (alerta is not None and alerta["urgencia"].lower() == "critico"
                and estado_visual_alerta != "confirmando" and not buzzer.passos):
            buzzer.tocar(Buzzer.ALERTA_CRITICO, agora)
        cor_led, periodo_led = LED_STATUS.get(conexao, ((255, 255, 255), 600))

        if conexao != conexao_led_anterior:
            inicio_pulso_led = agora
            conexao_led_anterior = conexao

        if periodo_led is None:
            aceso_led = True
        else:
            decorrido = ticks_diff(agora, inicio_pulso_led)
            fase_led = decorrido % periodo_led
            if decorrido >= periodo_led:
                inicio_pulso_led = ticks_add(agora, -fase_led)
            aceso_led = fase_led < periodo_led // 2
        if (aceso_led != brilho_led_anterior or cor_led != cor_led_anterior
                or brilho_led_rgb != nivel_led_anterior):
            atualizar_led_rgb(leds_rgb, aceso_led, cor_led, brilho_led_rgb)
            brilho_led_anterior = aceso_led
            cor_led_anterior = cor_led
            nivel_led_anterior = brilho_led_rgb

        if prazo_foco is not None:
            segundos = max(0, (ticks_diff(prazo_foco, agora) + 999) // 1000)
            redesenhar = redesenhar or segundos != segundos_foco
            segundos_foco = segundos
            if not segundos:
                prazo_foco = None
                buzzer.tocar(Buzzer.SOM_FOCO, agora)

        deslocamento_menu = 0
        mudou_contexto = False
        for indice in entradas:
            if indice < len(botoes):
                botao = botoes[indice]
                gesto = botao.gesto(agora)
                passo = -1 if indice == 0 else 1
                confirmar = indice == 2 or (indice == 1 and gesto == "longo")
            else:
                passo = encoder.ler()
                gesto = "giro" if passo else None
                confirmar = False
            if gesto is not None and not mudou_contexto:
                if indice < len(Buzzer.SONS):
                    buzzer.tocar(Buzzer.SONS[indice], agora)
                ultimo_clique = agora
                retorno_ao_sono = False
                acordou = descanso
                descanso = False
                redesenhar = True
                aviso_menu = None
                if monitor.alerta_atual is not None:
                    if GPIO_CONFIRMAR is not None and indice == 2:
                        monitor.solicitar_confirmacao_alerta()
                    elif GPIO_CONFIRMAR is None and indice == 1 and gesto == "longo":
                        monitor.solicitar_confirmacao_alerta()
                    elif indice == 0:
                        alerta_scroll = max(0, alerta_scroll - 1)
                    elif indice == 1:
                        max_scroll = max(0, len(linhas_alerta_atual) - 3)
                        alerta_scroll = min(max_scroll, alerta_scroll + 1)
                    continue
                if painel or acordou:
                    mudou_contexto = True
                    painel = False
                    inicio = False
                    no_menu = True
                    item_config = None
                    editando = False
                    editando_led = False
                    editando_deep_sleep = False
                    editando_intervalo_alertas = False
                    continue
                if segundos_foco is not None:
                    if confirmar:
                        mudou_contexto = True
                        prazo_foco = None
                        segundos_foco = None
                        no_menu = True
                    continue
                if gesto == "longo" and indice == 0:
                    if inicio and acao_atalho is None and monitor.acao_pc[0] is None:
                        acao_atalho = ACOES_FAVORITAS[favorito]
                        monitor.acao_pc = (MENU[acao_atalho][1], "EXECUTANDO...")
                    elif item_config is None and no_menu and selecionado in ACOES_FAVORITAS:
                        favorito = ACOES_FAVORITAS.index(selecionado)
                        salvar_config(nvs, "favorito_v3", favorito)
                        aviso_menu = "FAVORITO"
                    continue
                if acao_atalho is not None:
                    if confirmar:
                        acao_atalho = None
                        no_menu = True
                        mudou_contexto = True
                    continue
                if inicio:
                    if confirmar:
                        mudou_contexto = True
                        inicio = False
                        no_menu = True
                    else:
                        metrica = (metrica + passo) % len(GRAFICOS)
                elif item_config is not None:
                    if confirmar:
                        if editando_led:
                            salvar_config(nvs, "brilho_led", brilho_led_rgb)
                            editando_led = False
                            mudou_contexto = True
                        elif editando_deep_sleep:
                            salvar_config(nvs, "deep_sleep_idx", deep_sleep_indice)
                            editando_deep_sleep = False
                            mudou_contexto = True
                        elif editando_intervalo_alertas:
                            salvar_config(
                                nvs, "poll_sono", intervalo_alertas_indice
                            )
                            editando_intervalo_alertas = False
                            mudou_contexto = True
                        elif editando:
                            salvar_config(nvs, "volume", volume_buzzer)
                            editando = False
                            mudou_contexto = True
                        elif item_config == CONFIG_ROTACAO:
                            rotacao = 1 - rotacao
                            salvar_config(nvs, "rotacao", rotacao)
                        elif item_config == CONFIG_VOLUME:
                            editando = True
                            mudou_contexto = True
                        elif item_config == CONFIG_BRILHO_LED:
                            editando_led = True
                            mudou_contexto = True
                        elif item_config == CONFIG_DEEP_SLEEP:
                            editando_deep_sleep = True
                            mudou_contexto = True
                        elif item_config == CONFIG_INTERVALO_ALERTAS:
                            editando_intervalo_alertas = True
                            mudou_contexto = True
                        elif item_config == CONFIG_VOLTAR:
                            item_config = None
                            editando = False
                            editando_led = False
                            editando_deep_sleep = False
                            editando_intervalo_alertas = False
                            mudou_contexto = True
                    else:
                        if editando_led:
                            brilho_led_rgb = max(0, min(100, brilho_led_rgb + passo * 10))
                            buzzer.tocar(Buzzer.SONS[1 if passo > 0 else 0], agora)
                        elif editando_deep_sleep:
                            deep_sleep_indice = (
                                deep_sleep_indice + passo
                            ) % len(OPCOES_DEEP_SLEEP_S)
                            buzzer.tocar(Buzzer.SONS[1 if passo > 0 else 0], agora)
                        elif editando_intervalo_alertas:
                            intervalo_alertas_indice = (
                                intervalo_alertas_indice + passo
                            ) % len(OPCOES_INTERVALO_ALERTAS_S)
                            buzzer.tocar(Buzzer.SONS[1 if passo > 0 else 0], agora)
                        elif editando:
                            volume_buzzer = max(0, min(100, volume_buzzer + passo * 10))
                            buzzer.volume = volume_buzzer
                            buzzer.tocar(Buzzer.SONS[1 if passo > 0 else 0], agora)
                        else:
                            item_config = (item_config + passo) % (CONFIG_VOLTAR + 1)
                            deslocamento_menu += passo
                elif confirmar:
                    destino = MENU[selecionado][1]
                    if not no_menu:
                        no_menu = True
                        mudou_contexto = True
                    elif destino == "config":
                        item_config = 0
                        mudou_contexto = True
                    elif no_menu and destino == "painel":
                        painel = True
                        no_menu = False
                        mudou_contexto = True
                    elif no_menu and destino == "graficos":
                        inicio = True
                        no_menu = False
                        mudou_contexto = True
                    elif destino == "pc":
                        prazo_foco = ticks_add(agora, POMODORO_MS)
                        segundos_foco = POMODORO_MS // 1000
                        no_menu = False
                        mudou_contexto = True
                        continue
                    elif isinstance(destino, str) and destino not in ("config", "graficos", "painel"):
                        if monitor.acao_pc[0] is None:
                            monitor.acao_pc = (destino, "EXECUTANDO...")
                            no_menu = False
                            mudou_contexto = True
                    elif isinstance(destino, int):
                        no_menu = False
                        mudou_contexto = True
                    else:
                        no_menu = not no_menu
                        mudou_contexto = True
                else:
                    selecionado = (selecionado + passo) % len(MENU)
                    deslocamento_menu += passo
                    mudou_contexto = not no_menu
                    no_menu = True
                redesenhar = True

        if mudou_contexto:
            for botao in botoes:
                botao.cancelar()
        if not inicio and historico_exibido is not None:
            historico_exibido = None
            for indice in range(AMOSTRAS):
                valores_grafico[indice] = None
        destino = MENU[selecionado][1]
        minuto_painel = time() // 60 if painel and not descanso else None
        bateria_painel = None
        if painel and snapshot[0] in ("LIVE", "ALERTA") and snapshot[1]:
            bateria_painel = snapshot[1][tela_bateria][1]
        menu_principal = no_menu and item_config is None
        rodape_menu = aviso_menu or snapshot[0]
        if alerta is not None:
            tela_atual = ("alerta", id_alerta)
        elif segundos_foco is not None:
            tela_atual = ("foco",)
        elif painel:
            tela_atual = ("painel",)
        elif inicio:
            tela_atual = ("grafico", metrica)
        elif item_config is not None:
            if editando_led:
                tela_atual = ("led",)
            elif editando_deep_sleep:
                tela_atual = ("deep_sleep",)
            elif editando_intervalo_alertas:
                tela_atual = ("intervalo_alertas",)
            elif editando:
                tela_atual = ("volume",)
            else:
                tela_atual = ("ajustes",)
        elif no_menu:
            tela_atual = ("menu",)
        else:
            tela_atual = ("detalhe", selecionado)

        troca_tela = tela_atual != tela_exibida
        if tela_atual[0] in ("menu", "ajustes"):
            indice = selecionado if menu_principal else item_config
            total = len(MENU) if menu_principal else CONFIG_VOLTAR + 1
            if troca_tela:
                carrossel.fixar(indice * PASSO_CARROSSEL)
            elif indice != indice_carrossel:
                passo = (indice - indice_carrossel) % total
                if deslocamento_menu < 0:
                    passo -= total
                alvo = carrossel.alvo + passo * PASSO_CARROSSEL
                atual = carrossel.valor(agora)
                # Limita o atraso visual e recentraliza a coordenada circular.
                limite = 2 * PASSO_CARROSSEL
                atual = max(alvo - limite, min(alvo + limite, atual))
                periodo = total * PASSO_CARROSSEL
                carrossel.fixar(atual - alvo + alvo % periodo)
                carrossel.mover(alvo % periodo, agora, 220, mola)
            indice_carrossel = indice
        else:
            carrossel.fixar(0)

        tela_detalhe = tela_atual[0] == "detalhe"
        percentual = None
        if tela_detalhe and isinstance(destino, int) and snapshot[1] is not None:
            percentual = snapshot[1][destino][1]
        if percentual is None:
            progresso.fixar(0)
        else:
            if troca_tela:
                progresso.fixar(0)
            if percentual != progresso.alvo:
                progresso.mover(percentual, agora, 420, ease_in_out)

        if painel and not descanso and (troca_tela or minuto_painel != minuto_exibido):
            relevo.fixar(2)
            relevo.mover(0, agora, 380, ease_in_out)
        animando = (carrossel.ativo(agora) or transicao.fase.ativo(agora)
                    or progresso.ativo(agora) or (painel and relevo.ativo(agora)))
        fim_animacao = quadro_animado and not animando
        if proximo_quadro is not None and ticks_diff(agora, proximo_quadro) >= 0:
            proximo_quadro = None
        pronto = proximo_quadro is None
        inicio_quadro = ticks_ms() if diagnostico is not None else agora
        if segundos_foco is None and (
            descanso or ticks_diff(agora, ultimo_clique) >= INATIVIDADE_MS
        ):
            intervalo = ticks_diff(agora, ultimo_quadro)
            periodo = QUADRO_MS
            if pronto and (not descanso or intervalo >= periodo):
                fase = fase + intervalo if descanso else 0
                fase_descanso = fase % CICLO_DESCANSO_MS
                if fase_descanso < DVD_DESCANSO_MS:
                    desenhar_nenza_dvd(oled, fase % CICLO_DVD_MS)
                else:
                    desenhar_hiperespaco(oled, fase_descanso - DVD_DESCANSO_MS)
                quadro_novo = True
                ultimo_quadro = agora
                proximo_quadro = ticks_add(agora, QUADRO_MS)
                tela_exibida = ("descanso",)
                descanso = True
        elif pronto and (
            redesenhar
            or troca_tela
            or animando
            or fim_animacao
            or (menu_principal and rodape_menu != rodape_menu_exibido)
            or (tela_detalhe and isinstance(destino, int) and snapshot is not exibido)
            or ((acao_atalho is not None or (tela_detalhe and isinstance(destino, str)))
                and resultado_pc is not acao_exibida)
            or (painel and (
                monitor.revisao_historico != painel_exibido
                or monitor.revisao_meteorologia != meteorologia_exibida
                or bateria_painel != bateria_exibida
                or minuto_painel != minuto_exibido
                or conexao != estado_painel_exibido
            ))
            or (inicio and (
                monitor.revisao_grafico(metrica) != historico_exibido
                or (exibido is None or snapshot[0] != exibido[0])
            ))
        ):
            if troca_tela and tela_exibida is not None and oled_pronto:
                origem = tela_exibida[0]
                atual = tela_atual[0]
                if origem == "descanso":
                    eixo = 0
                else:
                    eixo = -1 if atual == "menu" else 1
                transicao.iniciar(oled, agora, eixo)
            if alerta is None:
                alerta_tela_exibida = None
            if alerta is not None:
                desenhar_alerta(
                    oled, alerta, estado_visual_alerta, tecla_volta,
                    linhas_alerta_atual, alerta_scroll,
                )
                alerta_tela_exibida = chave_visual_alerta
            elif segundos_foco is not None:
                desenhar_foco(oled, segundos_foco, tecla_volta)
            elif acao_atalho is not None:
                desenhar_acao(oled, acao_atalho, resultado_pc[1], tecla_volta)
            elif painel:
                painel_exibido, amostra = monitor.ultima_amostra()
                meteorologia_exibida, meteorologia = monitor.ultima_meteorologia()
                bateria_exibida = bateria_painel
                desenhar_painel(oled, amostra, minuto_painel * 60, bateria_painel,
                                meteorologia, conexao, round(relevo.valor(agora)))
                estado_painel_exibido = conexao
                minuto_exibido = minuto_painel
            elif inicio:
                historico_exibido, quantidade = monitor.copiar_metrica(metrica, valores_grafico)
                conexao = snapshot[0]
                desenhar_grafico(oled, metrica, valores_grafico, quantidade, conexao, tecla_volta)
            elif item_config is not None:
                if editando_led:
                    desenhar_brilho_led(oled, brilho_led_rgb, tecla_volta + " OK")
                elif editando_deep_sleep:
                    desenhar_deep_sleep(
                        oled, OPCOES_DEEP_SLEEP_S[deep_sleep_indice],
                        tecla_volta + " OK",
                    )
                elif editando_intervalo_alertas:
                    desenhar_intervalo_alertas(
                        oled,
                        OPCOES_INTERVALO_ALERTAS_S[intervalo_alertas_indice],
                        tecla_volta + " OK",
                    )
                elif editando:
                    desenhar_volume(oled, volume_buzzer, tecla_volta + " OK")
                else:
                    desenhar_menu(oled, item_config, aviso_menu or "Ajustes", carrossel.valor(agora),
                                  tecla_volta + " OK", ajustes=True)
            elif no_menu:
                desenhar_menu(oled, selecionado, rodape_menu, carrossel.valor(agora),
                              tecla_volta + " OK")
                rodape_menu_exibido = rodape_menu
            elif isinstance(destino, int):
                desenhar_tela(oled, destino, snapshot, progresso.valor(agora))
            else:
                desenhar_acao(oled, selecionado, resultado_pc[1], tecla_volta)
            acao_exibida = resultado_pc
            exibido = snapshot
            transicao.aplicar(oled, agora)
            quadro_novo = True
            proximo_quadro = ticks_add(agora, QUADRO_MS)
            tela_exibida = tela_atual
            quadro_animado = animando or transicao.fase.ativo(agora)
            redesenhar = False

        envio_oled_pendente = envio_oled_pendente or quadro_novo
        enviado = erro_oled = False
        if envio_oled_pendente and (tentar_oled is None or ticks_diff(agora, tentar_oled) >= 0):
            try:
                if not oled_pronto:
                    oled.init_display(clear=False, rotation=rotacao)
                    oled_pronto = True
                    rotacao_exibida = rotacao
                    enviado = True
                else:
                    if rotacao_exibida != rotacao:
                        oled.rotate(rotacao)
                        rotacao_exibida = rotacao
                    enviado = oled.show()
            except (OSError, MemoryError) as erro:
                print("[OLED]", erro)
                oled_pronto = False
                transicao.fase.fixar(1)
                erro_oled = True
                tentar_oled = ticks_add(ticks_ms(), 1000)
            else:
                envio_oled_pendente = False
                tentar_oled = None
        if diagnostico is not None:
            diagnostico.registrar(agora, ticks_ms(), inicio_quadro, enviado, erro_oled)

        if DIAGNOSTICO_MEMORIA and ticks_diff(agora, ultimo_diagnostico) >= 60_000:
            medir_memoria("Operacao", coletar=False)
            ultimo_diagnostico = agora
        tempo_deep_sleep_ms = OPCOES_DEEP_SLEEP_S[deep_sleep_indice] * 1000
        intervalo_alertas_s = OPCOES_INTERVALO_ALERTAS_S[
            intervalo_alertas_indice
        ]
        poll_alertas_concluido = (
            retorno_ao_sono
            and monitor.revisao_poll_alertas != revisao_poll_alertas_inicial
            and alerta is None
            and monitor.alerta_atual is None
        )
        if (
            not deep_sleep_falhou
            and (descanso or poll_alertas_concluido)
            and alerta is None
            and segundos_foco is None
            and (
                poll_alertas_concluido
                or (
                    tempo_deep_sleep_ms
                    and ticks_diff(agora, ultimo_clique) >= tempo_deep_sleep_ms
                )
            )
            and all(botao.pin.value() for botao in botoes)
        ):
            try:
                entrar_em_deep_sleep(
                    oled, oled_pronto, leds_rgb, buzzer, botoes, wifi,
                    intervalo_alertas_s,
                )
            except (ImportError, AttributeError, OSError, RuntimeError,
                    TypeError, ValueError) as erro:
                print("[ENERGIA] Deep sleep indisponivel:", erro)
                deep_sleep_falhou = True
                redesenhar = True
                envio_oled_pendente = True
                brilho_led_anterior = -1
        sleep_ms(5)


if __name__ == "__main__":
    main(wifi_boot)
