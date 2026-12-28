import gc
from time import ticks_diff


def medir_memoria(etapa, flash=False, coletar=True):
    if coletar:
        gc.collect()
    print("[MEM]", etapa, "RAM livre:", gc.mem_free(), "RAM usada:", gc.mem_alloc())
    try:
        import esp32
        regioes = esp32.idf_heap_info(esp32.HEAP_DATA)
    except (AttributeError, ImportError, MemoryError, OSError) as erro:
        print("[MEM] Heap ESP-IDF indisponivel:", erro)
    else:
        print("[MEM] Heap ESP-IDF (total, livre, maior bloco, minimo):", regioes)
    if flash:
        import os
        fs = os.statvfs("/")
        print("[MEM] Flash livre:", fs[0] * fs[3])


class DiagnosticoInterface:
    def __init__(self, agora):
        self.anterior = self.periodo = agora
        self.uptime = self.loops = self.tempo_loop = 0
        self.quadros = self.tempo_quadro = self.erros = 0

    def registrar(self, inicio, agora, inicio_quadro, enviado, erro):
        self.uptime += ticks_diff(agora, self.anterior)
        self.anterior = agora
        self.loops += 1
        self.tempo_loop += ticks_diff(agora, inicio)
        self.erros += int(erro)
        if enviado:
            self.quadros += 1
            self.tempo_quadro += ticks_diff(agora, inicio_quadro)
        intervalo = ticks_diff(agora, self.periodo)
        if intervalo >= 10_000:
            print("[UI] FPS {:.1f} | quadro {:.1f} ms | loop {:.1f} ms | uptime {} s | erros OLED {}"
                  .format(self.quadros * 1000 / intervalo,
                          self.tempo_quadro / max(1, self.quadros),
                          self.tempo_loop / self.loops, self.uptime // 1000, self.erros))
            medir_memoria("Interface", coletar=False)
            self.periodo = agora
            self.loops = self.tempo_loop = self.quadros = self.tempo_quadro = 0
