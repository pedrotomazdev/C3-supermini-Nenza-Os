from machine import Pin, PWM
from time import ticks_add, ticks_diff, ticks_ms
from config import DEBOUNCE_MS, TOQUE_LONGO_MS


class Botao:
    def __init__(self, gpio):
        self.pin = Pin(gpio, Pin.IN, Pin.PULL_UP)
        self.pressionado = False
        self.inicio_pressao = None
        self.estado_bruto = False
        self.mudou_em = None
        self.ignorar = False

    def gesto(self, agora):
        bruto = self.pin.value() == 0
        gesto = None
        # Operacoes demoradas no loop podem atravessar o intervalo de debounce.
        if self.estado_bruto != self.pressionado and ticks_diff(agora, self.mudou_em) >= DEBOUNCE_MS:
            self.pressionado = self.estado_bruto
            if self.pressionado:
                if not self.ignorar:
                    self.inicio_pressao = self.mudou_em
            else:
                self.ignorar = False
                if self.inicio_pressao is not None:
                    duracao = ticks_diff(self.mudou_em, self.inicio_pressao)
                    self.inicio_pressao = None
                    gesto = "longo" if duracao >= TOQUE_LONGO_MS else "curto"
        if bruto != self.estado_bruto:
            self.estado_bruto = bruto
            self.mudou_em = agora
            if not bruto and not self.pressionado:
                self.ignorar = False
        if gesto is not None:
            return gesto
        if self.inicio_pressao is None:
            return None
        if bruto and ticks_diff(agora, self.inicio_pressao) >= TOQUE_LONGO_MS:
            self.cancelar()
            return "longo"
        return None

    def cancelar(self):
        self.inicio_pressao = None
        self.ignorar = self.estado_bruto or self.pressionado


def ler_config(nvs, chave, padrao, maximo):
    if nvs is None:
        return padrao
    try:
        valor = nvs.get_i32(chave)
    except OSError:
        return padrao
    return valor if 0 <= valor <= maximo else padrao


def salvar_config(nvs, chave, valor):
    if nvs is None:
        return False
    try:
        nvs.set_i32(chave, valor)
        nvs.commit()
    except OSError as erro:
        print("Configuracoes:", erro)
        return False
    return True


class Encoder:
    # A e B formam um codigo Gray. Mudancas invalidas nao geram passos.
    DELTAS = (0, -1, 1, 0, 1, 0, 0, -1, -1, 0, 0, 1, 0, 1, -1, 0)

    def __init__(self, pinos, transicoes):
        self.a = Pin(pinos[0], Pin.IN, Pin.PULL_UP)
        self.b = Pin(pinos[1], Pin.IN, Pin.PULL_UP)
        self.estado = self.a.value() * 2 + self.b.value()
        self.transicoes = transicoes
        self.contagem = self.lido = self.parcial = 0
        bordas = Pin.IRQ_RISING | Pin.IRQ_FALLING
        self.a.irq(self._mudou, bordas)
        self.b.irq(self._mudou, bordas)

    def _mudou(self, pin):
        estado = self.a.value() * 2 + self.b.value()
        if estado == self.estado:
            return
        delta = self.DELTAS[self.estado * 4 + estado]
        self.estado = estado
        self.parcial = self.parcial + delta if delta else 0
        if self.parcial == self.transicoes:
            self.contagem = (self.contagem + 1) & 0xffff
            self.parcial = 0
        elif self.parcial == -self.transicoes:
            self.contagem = (self.contagem - 1) & 0xffff
            self.parcial = 0

    def ler(self):
        # O callback escreve apenas contagem e o loop escreve apenas lido.
        contagem = self.contagem
        passos = ((contagem - self.lido + 32768) & 0xffff) - 32768
        self.lido = contagem
        return passos


class Buzzer:
    # Cada passo e (frequencia em Hz, duracao em ms); frequencia zero pausa.
    VOLTAR = ((800, 30), (400, 40))
    AVANCAR = ((600, 30), (1200, 40))
    CONFIRMAR = ((466, 134), (440, 134), (392, 134), (330, 669), (0, 14))
    SOM_FOCO = ((880, 150), (0, 80), (1175, 150), (0, 80), (1568, 350))
    ALERTA_ATENCAO = ((880, 130), (0, 80))
    ALERTA_ATRASADO = ((880, 130), (0, 100), (880, 130), (0, 300))
    ALERTA_CRITICO = ((1175, 180), (0, 100), (1175, 180), (0, 800))
    ALERTA_INFO = ()
    OMNITRIX_ATIVADO = (
        (1950, 150), (0, 12), (1480, 55), (1160, 75), (800, 75),
        (0, 10), (1160, 75), (800, 70), (1160, 75), (800, 110), (0, 50),
    )
    OMNITRIX_DESCARREGANDO = (
        (1950, 100), (0, 35), (1750, 100), (0, 35), (1480, 130),
        (0, 60), (1160, 180), (0, 70), (950, 220), (0, 100),
        (800, 300), (0, 120), (650, 450), (0, 200), (480, 650), (0, 100),
    )
    SOM_INICIAL = (
        (659, 120), (0, 14), (784, 120), (0, 14), (659, 120), (0, 14),
        (784, 120), (0, 14), (880, 120), (0, 14), (784, 120), (0, 14),
        (880, 120), (0, 14), (784, 120), (0, 14), (932, 120), (0, 14),
        (784, 120), (0, 14), (880, 120), (0, 14), (784, 120), (0, 14),
        (880, 120), (0, 14), (988, 120), (0, 14), (1175, 120), (0, 147),
    )
    SONS = (VOLTAR, AVANCAR, CONFIRMAR)

    def __init__(self, gpio, volume=70):
        self.pwm = PWM(Pin(gpio, Pin.OUT), freq=1000, duty_u16=0)
        self.volume = max(0, min(100, volume))
        self.passos = ()
        self.indice = 0
        self.prazo = ticks_ms()

    def tocar(self, passos, agora):
        self.pwm.duty_u16(0)
        self.passos = passos
        self.indice = 0
        self.prazo = agora
        self.atualizar(agora)

    def atualizar(self, agora):
        if not self.passos or ticks_diff(agora, self.prazo) < 0:
            return
        if self.indice >= len(self.passos):
            self.desligar()
            return
        frequencia, duracao_ms = self.passos[self.indice]
        if frequencia:
            self.pwm.freq(frequencia)
            self.pwm.duty_u16(32768 * self.volume // 100)
        else:
            self.pwm.duty_u16(0)
        self.prazo = ticks_add(agora, duracao_ms)
        self.indice += 1

    def desligar(self):
        self.pwm.duty_u16(0)
        self.passos = ()
