# Nenza OS Light 1.2 — ESP32-C3 SuperMini

Firmware em **MicroPython** para uma **ESP32-C3 SuperMini** com display OLED SSD1306 de 128 × 64 pixels e três botões. A placa monitora o **NenzaHub**, executa ações do **Ultimate Nenza** e oferece gráficos, modo foco e descanso Nenza DVD.

> **Estado desta versão** — Firmware modular com validação em computador. Os testes na ESP32 e as medições de memória estão pendentes.

## Alterações desta versão

- O motor usa o tempo decorrido e limita a atualização do OLED a até 25 quadros/s. A composição das transições reserva dois buffers de 1 KiB.

- O relógio de Brasília sincroniza via NTP quando há internet e mostra traços enquanto a data do RTC estiver indisponível.
- Painel com relógio ampliado, logo Nenza, bateria do NenzaHub, conexão, ping, temperatura e pressão; temperatura e pressão aparecem na faixa inferior. Qualquer botão abre o menu a partir da tela inicial ou do descanso de tela.
- Firmware dividido em módulos de configuração, periféricos, telas, descanso de tela, monitoramento e transporte HTTP. A thread de rede continua separada do loop do OLED.
- Gráficos com buffer circular de 60 amostras e reutilização do buffer de desenho. O cliente HTTP fecha o socket antes de decodificar o JSON. O diagnóstico de memória pode ser ativado em `config.py`.
- As credenciais de Wi-Fi, API e serviços são lidas diretamente de `secrets.py`; não há portal nem configuração de rede pelo menu.
- Remoção das opções **Chuck Norris**, **Testar conexão** e **Minimizar Nenza**. Se **Testar conexão** ou **Minimizar Nenza** era o favorito, o atalho passa a abrir **Ultimate Nenza**. Os demais favoritos mantêm a ação original. O gráfico de ping do NenzaHub continua disponível.

## Funcionalidades

### Monitoramento do NenzaHub

- Conecta-se à rede Wi-Fi configurada e consulta periodicamente a API HTTP indicada por `API_URL`.
- Atualiza os dados a cada **15 segundos**.
- Mantém os detalhes de estado disponíveis na API e apresenta as métricas numéricas na tela de gráficos.
- Mostra estados de conexão como `CONECTANDO`, `LIVE`, `ALERTA`, `SEM WIFI`, `API FALHOU` e `ERRO REDE`.
- Preserva o último conjunto de telas recebido quando a API deixa de responder, exibindo a indicação de cache.
- Mantém até **60 amostras** para ping, CPU, RAM, temperatura e uso da GPU, sinal Wi-Fi, bateria e disco.
- Acrescenta os gráficos de temperatura e pressão com buckets da última hora obtidos em `http://<IP-LOCAL>:8084/api/meteorologia/historico/ultima-hora`, atualizados a cada minuto.

### Alertas do NenzaHub

- Consulta `GET /api/alertas/pendentes` a cada **20 segundos**, usando `NENZA_TOKEN` no cabeçalho Bearer.
- Durante o deep sleep, pode acordar por temporizador no intervalo configurado em Ajustes, consultar alertas e voltar a dormir se não houver nenhum pendente.
- Mostra o primeiro alerta pendente em uma tela prioritária; os botões 1 e 2 rolam a mensagem para cima e para baixo, e o botão 3 confirma. A confirmação envia `POST /api/alertas/<id>/ack` com `{"origem":"esp32"}`; se falhar, o alerta continua na tela para permitir nova tentativa.
- Alertas `info` não tocam; `atencao` toca uma vez, `atrasado` toca duas vezes e `critico` repete o aviso até o ACK ser aceito.
- A tela remove acentos comuns e substitui caracteres não ASCII sem mapeamento por `?`, evitando glifos inválidos no OLED.

### Controle remoto do PC

Envia comandos HTTP para o serviço **NenzaBuddy**, na porta **8085**, utilizando autenticação por token. O menu inclui ações para:

- Abrir o Ultimate Nenza.
- Abrir Chrome, Brave e Discord.
- Acionar NenzaHub, NenzaHome e NenzaLab.

Os nomes dos comandos são enviados conforme os identificadores definidos em `MENU`. A execução depende de um serviço externo que aceite `POST /nenzabuddy/commands/<comando>` e responda com JSON.

### Interface e recursos locais

- Os gráficos exibem ping, temperatura da CPU e GPU, uso da RAM e GPU, sinal Wi-Fi, bateria e disco.
- Menu em carrossel com ícones em pixel art, transições entre telas e navegação durante o movimento.
- Navegação por três botões físicos, com ações de toque curto e longo.
- Deep sleep opcional após inatividade, configurável em Ajustes; os botões 1 e 2 acordam a placa, e consultas temporizadas podem verificar alertas durante o sono.
- Favoritos persistentes para atalhos de comandos do PC.
- Favorito persistente por **NVS**.
- Temporizador de foco de **25 minutos**.
- Descanso de tela após **60 segundos** de inatividade, alternando entre Nenza DVD e um efeito de hiperespaço com estrelas em movimento.

Envie até 25 quadros por segundo. Os quadros de onda podem intercalar com `SPEC` e `MEDIA`. O OLED limpa a última forma de onda após 1,5 segundo sem receber um quadro válido.

## Hardware e pinagem

A tabela reflete **os pinos usados pelo firmware**; confira as ligações físicas antes de executar.

| Componente | GPIO | Configuração |
| --- | --- | --- |
| OLED SSD1306 — SDA | **7** | `SoftI2C`, endereço `0x3C` |
| OLED SSD1306 — SCL | **6** | `SoftI2C`, 400 kHz |
| Buzzer passivo — sinal | **3** | PWM, volume configurado em `config.py` |
| LED RGB NeoPixel — dados | **10** | WS2812/NeoPixel, brilho ajustável no menu |
| Botão 1 — voltar | **0** | Entrada com `PULL_UP`, acionamento em GND |
| Botão 2 — próximo | **1** | Entrada com `PULL_UP`, acionamento em GND |
| Botão 3 — confirmar | **2** | Entrada com `PULL_UP`, acionamento em GND |

**Observações elétricas:**

- GPIO2, GPIO8 e GPIO9 são pinos de strapping do ESP32-C3. Não mantenha o botão 3 pressionado durante o reset e confirme que o OLED/cabeamento I²C não força SDA ou SCL para baixo na inicialização.
- O NeoPixel RGB usa o GPIO10 para indicar o estado do servidor: verde contínuo para LIVE, âmbar pulsante para ALERTA, azul pulsante ao conectar, vermelho em pulsos rápidos sem Wi-Fi, roxo quando a API falha e ciano em erro interno de rede. Estados desconhecidos ficam brancos. O brilho inicial vem de `BRILHO_LED_RGB` em `config.py` e pode ser ajustado em Configurações.
- O buzzer passivo usa PWM na GPIO3: toca o efeito inicial ao ligar, sons curtos ao navegar e confirmar, um aviso ao concluir o modo foco e efeitos distintos quando o servidor cai ou reconecta (sem som na primeira conexão após ligar). O volume pode ser ajustado por `VOLUME_BUZZER`.
- **Não aplique 5 V diretamente nos GPIOs da ESP32.**

## Controles

Toque no botão 1 (GPIO0) para ir ao item anterior, no botão 2 (GPIO1) para avançar e no botão 3 (GPIO2) para confirmar. Segure por pelo menos 650 ms para usar a ação longa do botão 2.

| Contexto | Botões 1 / 2 | Botão 3 / segurar o botão 2 |
| --- | --- | --- |
| Tela inicial ou descanso | Abrir menu com qualquer botão | Abrir menu |
| Menu principal | Item anterior / próximo | Abrir item |
| Gráficos | Gráfico anterior / próximo | Voltar ao menu |
| Configurações | Anterior / próximo | Abrir opção ou voltar |
| Volume do buzzer | Diminuir / aumentar em passos de 10% | Salvar |
| Brilho do LED | Diminuir / aumentar em passos de 10% | Salvar |
| Sono profundo | Tempo anterior / próximo | Salvar |
| Alertas no sono | Intervalo anterior / próximo | Salvar |
| Modo foco | — | Cancelar |
| Tela da API ou resultado de comando | Voltar ao menu e navegar | Voltar ao menu |

O terceiro botão está configurado em `GPIO_CONFIRMAR`. Para mudar os pinos, ajuste `GPIO_BOTOES` e `GPIO_CONFIRMAR` em `config.py`. Configure os pinos A/B do encoder em `GPIO_ENCODER` e o número de transições por passo em `TRANSICOES_ENCODER`. O encoder usa entradas pull-up e navega nos mesmos contextos dos botões 1 e 2.

Segure o botão 1 no menu para salvar o comando selecionado como favorito. Nos gráficos, segure o botão 1 para executar o favorito.

## Estrutura do menu

O código define os seguintes itens, nesta ordem:

1. ULTIMATE NENZA
2. ABRIR CHROME
3. ABRIR NENZAHUB
4. NENZAHOME
5. NENZALAB
6. ABRIR BRAVE
7. ABRIR DISCORD
8. MODO FOCO
9. CONFIGURACOES
10. GRAFICOS
11. TELA INICIAL
**Nota:** o item `MODO FOCO` inicia o temporizador local; não é um comando HTTP. O item `GRAFICOS` abre as métricas de health e os gráficos de temperatura/pressão da última hora, navegáveis pelos botões 1 e 2.

## Arquivos e dependências

### Arquivos locais esperados

```text
/
├── main.py          # Entrada, inicialização e loop de interface
├── config.py        # Constantes e chave de diagnóstico
├── perifericos.py   # Botões e NVS
├── telas.py         # Menu, telas e gráficos
├── movimento.py     # Interpolacao e composicao de transicoes
├── animacoes.py     # Descanso Nenza DVD e glifos do painel
├── monitor.py       # Wi-Fi, API, comandos e histórico
├── http_json.py     # Transporte HTTP e decodificação JSON
├── diagnostico.py   # Medições opcionais
├── secrets.py       # Configurações privadas de rede e integração
└── ssd1306.py       # Driver MicroPython do OLED
```

O `main.py` utiliza módulos integrados ou normalmente disponíveis em builds compatíveis de MicroPython para ESP32: `machine`, `time`, `esp32`, `_thread`, `network`, `socket` e `json`.

O driver `ssd1306.py` deve estar disponível na placa, salvo se já estiver incluído no firmware utilizado.

### Configuração privada

Configure o arquivo local `secrets.py` e copie-o para a raiz da placa:

```python
WIFI_SSID = "NOME_DA_REDE"
WIFI_PASSWORD = "SENHA_DA_REDE"
API_URL = "http://192.168.15.69:8080/api/health"

NENZA_HOST = "192.168.1.100"
NENZA_TOKEN = "TOKEN_DO_SERVICO"

```

`WIFI_SSID`, `WIFI_PASSWORD` e `API_URL` são obrigatórios. O endereço e a rota acima são **exemplos**. Ajuste `API_URL` para o endpoint real que devolve o JSON esperado pelo painel. O código atual pressupõe URL **HTTP** com caminho e permite porta explícita; não há suporte genérico a URLs HTTPS nesse monitor local.

`NENZA_HOST` e `NENZA_TOKEN` são usados nos comandos remotos e podem ser omitidos se esse recurso não for utilizado.

**Segurança:** `secrets.py` está no `.gitignore`; não publique suas credenciais em repositórios públicos.

```gitignore
secrets.py
__pycache__/
*.pyc
.env
```

## Formato esperado da API de monitoramento

O firmware espera um objeto JSON com `status` textual e utiliza, quando disponíveis, campos como:

```json
{
  "status": "ok",
  "latency": { "networkPingMs": 12 },
  "uptime": { "systemSeconds": 3600 },
  "cpu": { "cores": 8, "temperature": 45 },
  "gpu": { "temperature": 52, "usagePercent": 35 },
  "thermal": { "averageTemp": 42 },
  "memory": { "usagePercent": 55, "usedMB": 2200, "totalMB": 4000 },
  "wifi": { "ip": "192.168.1.100", "signalPercent": 80, "linkSpeedMbps": 150 },
  "android": {
    "battery": { "percentage": 75, "temperature": 30, "plugged": "PLUGGED" },
    "disk": { "usagePercent": 60, "used": "60 GB", "available": "40 GB" }
  }
}
```

Este JSON é **ilustrativo**, elaborado a partir dos campos acessados pelo código; não é uma especificação oficial do servidor. Valores ausentes são tratados de maneiras diferentes conforme a tela. O campo `status` é obrigatório para que a resposta seja considerada válida.

## Instalação e execução

1. Conecte a placa, interrompa o firmware com Ctrl+C e confirme que o REPL está acessível. Use o Thonny ou uma ferramenta equivalente.
2. Copie para o computador o `main.py` funcional, o driver e os demais arquivos da placa. Guarde a cópia de `secrets.py` em local privado. Registre a versão do MicroPython e confira o espaço com `os.statvfs("/")`.
3. Envie os módulos listados acima, incluindo o `secrets.py` configurado e o `ssd1306.py`, se necessário. Envie o novo ponto de entrada como `main_novo.py`.
4. No REPL, execute `import main_novo; main_novo.main()` e faça os testes abaixo. Após o teste, interrompa a aplicação e faça um reset para encerrar a thread de teste antes de executar novamente. O reset ainda inicializará o firmware anterior.
5. Com a nova versão validada, interrompa o firmware anterior, renomeie `main.py` para `main_anterior.py` e `main_novo.py` para `main.py`. Reinicie a placa e valide a inicialização automática.
6. Para restaurar, interrompa o novo firmware pelo REPL, renomeie o novo `main.py`, restaure os módulos da mesma versão do backup e devolva `main_anterior.py` ao nome `main.py`. Reinicie. O procedimento usa o sistema de arquivos e preserva o firmware MicroPython e a NVS.

### Validação na placa

- Inicialize a frio e confira OLED, botões, toques longos, favoritos e navegação no menu.
- Percorra as telas e os gráficos. Deixe o histórico ultrapassar 60 amostras e confira a ordem, lacunas em falhas e a reconexão Wi-Fi.
- Publique alertas de cada urgência, confirme no botão dedicado e confira que falhas no ACK mantêm o alerta na tela para nova tentativa.
- Teste os comandos remotos em um PC autorizado. Verifique a resposta dos controles durante uma consulta lenta.
- Teste o aviso visual do Pomodoro e as animações. Reinicie para confirmar a persistência das configurações NVS.

### Memória e compatibilidade

- **Flash** — `os.statvfs("/")` mede o espaço do sistema de arquivos. Confira-o antes de transferir a versão de teste e manter a cópia anterior na placa.
- **Compilação no boot** — Cada arquivo fonte é compilado separadamente no import. Módulos menores podem diminuir o pico do compilador. O heap necessário para manter todos os módulos depende do build e do carregamento. Se o pico ocorrer antes da primeira linha de `main.py`, use uma medição no REPL antes de importar o ponto de entrada.
- **Execução** — Pilha da thread, corpo HTTP, árvore JSON e snapshots coexistentes são candidatos a picos. O limite do corpo continua em 16 KiB. Uma linha de cabeçalho ainda usa `readline()`, e o caminho chunked ainda converte o buffer para bytes antes do parse.
- **Medição** — `DIAGNOSTICO_MEMORIA` está ativado temporariamente em `config.py` para investigar a conexão Wi-Fi. Os logs mostram o heap MicroPython e as regiões de heap do ESP-IDF na inicialização, antes de conectar, em falhas de Wi-Fi, após a API local e a cada minuto. Cada tupla do ESP-IDF contém total, livre, maior bloco livre e mínimo livre. Desative a opção após coletar os dados. As amostras podem perder picos durante a compilação e não medem diretamente o uso máximo da pilha nativa.
- **Pré-compilação** — Se o gargalo for a compilação no dispositivo, confira `sys.implementation._mpy` e use o `mpy-cross` compatível com o build da placa. Valide os módulos `.mpy` separadamente e mantenha `main.py` como ponto de entrada. A entrega usa fonte. As constantes continuam em um módulo compartilhado. A aplicação de `const()` merece medição no build alvo, especialmente para valores importados por vários módulos.

## Funcionamento interno

A aplicação combina dois fluxos principais:

- **Loop de interface (`main`)**: inicializa OLED, botões e NVS, lê entradas e redesenha telas conforme necessário.
- **Thread de monitoramento (`atualizar_servidor` / `monitorar_servidor`)**: conecta ao Wi-Fi, consulta a API e os alertas, atualiza telas e histórico, e processa comandos remotos e confirmações.

O monitor publica snapshots e mensagens como tuplas. O histórico tem 60 posições em um buffer circular, e a interface copia somente a série exibida para uma lista reutilizada. A trava cobre a escrita e a cópia do histórico. A renderização ocorre após a liberação da trava. O JSON bruto da API fica limitado à função que prepara o snapshot.

A thread mantém as operações bloqueantes de Wi-Fi, DNS, e HTTP fora do loop do OLED. Uma migração para `uasyncio` exigiria operações de rede cooperativas para preservar essa separação. O custo da pilha da thread continua presente.

O cliente HTTP implementado em `consultar_api()` aceita respostas JSON com `Content-Length`, transferência `chunked` ou corpo delimitado pelo fechamento da conexão, com limite de **16.384 bytes**.

## Configurações e valores padrão

| Parâmetro | Valor no código |
| --- | --- |
| Debounce | 30 ms |
| Pressionamento longo | 650 ms |
| Atualização da API | 15 s |
| Histórico de gráficos | 60 amostras |
| Inatividade até descanso de tela | 60 s |
| Deep sleep por inatividade | Desativado; 1, 5, 10 ou 30 min |
| Consulta de alertas durante deep sleep | 5 min por padrão; desativada, 1, 5, 10 ou 30 min |
| Temporizador de foco | 25 min |
| Descanso de tela | Nenza DVD após 60 s |

Configurações salvas em NVS podem substituir os valores iniciais.

O tempo de deep sleep é contado desde a última interação; a placa dorme depois que o descanso de tela já começou. Enquanto um alerta estiver aberto ou o modo foco estiver ativo, o deep sleep fica suspenso. Os botões 1 e 2 (GPIO0/1) acordam a placa; o botão 3 (GPIO2) não é fonte de wake porque esse GPIO é um pino de strapping. Com consultas durante o sono ativadas, o temporizador acorda a placa no intervalo selecionado, o firmware reconecta ao Wi-Fi e verifica os alertas; sem alerta pendente, volta a dormir. O tempo de boot e reconexão acrescenta alguns segundos entre as consultas efetivas. Se um alerta for encontrado, a placa permanece acordada para mostrá-lo e permitir o ACK. Cada wake reinicia o ESP32-C3 e reconecta ao Wi-Fi. O firmware precisa oferecer `esp32.wake_on_gpio` e `machine.wake_reason` ou `machine.wake_pins`; valide essas APIs no build MicroPython instalado.

## Limitações conhecidas e pontos de atenção

- **Memória:** a quantidade de flash livre e a RAM disponível precisam ser medidas na placa. O tamanho do arquivo, isoladamente, não demonstra qual recurso está esgotado.
- **Concorrência:** o monitoramento usa `_thread` e compartilha variáveis com a interface; futuras mudanças devem preservar consistência e responsividade.
- **Rede bloqueante:** DNS, conexões e leitura de respostas podem bloquear a thread de monitoramento até o timeout configurado.
- **Limite de JSON:** respostas maiores que 16 KB são rejeitadas.
- **Dependência externa:** comandos de PC exigem o serviço NenzaBuddy; monitoramento exige API compatível.
- **Atualização segura:** mantenha uma cópia funcional antes de refatorar ou substituir arquivos.

---

**Nenza Corp**  
*𝕾𝖔 𝖞𝖔𝖚 𝖐𝖓𝖔𝖜 𝖎𝖙'𝖘 𝖌𝖔𝖔𝖉 👌*
