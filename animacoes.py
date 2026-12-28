from config import FAIXA_AMARELA_PX, QUADRO_MS

CICLO_DVD_MS = 86 * (64 - FAIXA_AMARELA_PX - 10) * QUADRO_MS * 2
CICLO_DESCANSO_MS = 80_000
DVD_DESCANSO_MS = 60_000
RAIOS_HIPERESPACO = (
    (3, 4), (18, 10), (39, 2), (58, 0), (82, 3), (108, 8), (126, 17),
    (127, 39), (121, 59), (101, 63), (75, 63), (48, 61), (21, 62),
    (2, 53), (0, 34), (1, 17), (31, 13), (52, 23), (75, 12), (98, 21),
    (112, 42), (91, 53), (66, 58), (39, 48), (17, 40), (14, 25),
)

DIGITOS_RELOGIO = (
    (7, 5, 5, 5, 7), (2, 6, 2, 2, 7), (7, 1, 7, 4, 7), (7, 1, 7, 1, 7),
    (5, 5, 7, 1, 1), (7, 4, 7, 1, 7), (7, 4, 7, 5, 7), (7, 1, 1, 1, 1),
    (7, 5, 7, 5, 7), (7, 5, 7, 1, 7), (0, 0, 7, 0, 0), (0, 2, 0, 2, 0),
)


def desenhar_logo_nenza(oled, x, y):
    oled.rect(x, y, 42, 10, 1)
    oled.text("NENZA", x + 1, y + 1)


def reflexo(posicao, limite):
    passo = posicao % (2 * limite)
    return min(passo, 2 * limite - passo)


def desenhar_nenza_dvd(oled, fase):
    x = reflexo(10 + fase * 2 // QUADRO_MS, 86)
    y = FAIXA_AMARELA_PX + reflexo(10 + fase // QUADRO_MS,
                                   64 - FAIXA_AMARELA_PX - 10)
    oled.fill(0)
    desenhar_logo_nenza(oled, x, y)



def desenhar_hiperespaco(oled, fase):
    oled.fill(0)
    cx, cy = 64, 32

    for indice, (destino_x, destino_y) in enumerate(RAIOS_HIPERESPACO):
        dx = destino_x - cx
        dy = destino_y - cy
        periodo = 5600 + (indice % 5) * 720
        ciclo = (fase * 1000 // periodo + indice * 97) % 1000
        progresso = ciclo / 1000
        distancia = progresso * progresso * (1.10 - progresso * 0.10)

        fim_x = int(cx + dx * distancia)
        fim_y = int(cy + dy * distancia)

        if progresso < 0.08:
            oled.pixel(fim_x, fim_y, 1)
        else:
            comprimento = int(1 + progresso * progresso * 42)
            inicio_x = int(fim_x - dx * comprimento / 90)
            inicio_y = int(fim_y - dy * comprimento / 90)
            oled.line(inicio_x, inicio_y, fim_x, fim_y, 1)

            if progresso > 0.58 and comprimento > 18:
                offset_x = 1 if abs(dx) >= abs(dy) else 0
                offset_y = 1 if abs(dy) > abs(dx) else 0
                oled.line(inicio_x + offset_x, inicio_y + offset_y,
                          fim_x + offset_x, fim_y + offset_y, 1)

    if fase < 1800:
        raio = 2 + fase * 26 // 1800
        oled.hline(cx - raio, cy, raio * 2 + 1, 1)
        oled.vline(cx, cy - raio, raio * 2 + 1, 1)
        oled.pixel(cx - raio - 2, cy, 1)
        oled.pixel(cx + raio + 2, cy, 1)

    oled.pixel(cx, cy, 1)
