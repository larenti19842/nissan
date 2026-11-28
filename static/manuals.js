/**
 * Offline Manuals Module for Nissan Kicks 2022 MT (P15) PRO Scanner.
 * Contains:
 *   1. Manual de Uso de la Aplicación
 *   2. Manual de Revisión Física, Contactos y Pruebas Manuales (B0010-13)
 * Plus interactive safety checklist (localStorage), instant search, jump links, and print support.
 */

const SRS_CHECKLIST_STORAGE_KEY = "kicks_srs_physical_safety_v1";

const SAFETY_CHECKLIST_ITEMS = [
  { id: "key_off", label: "Llave en OFF (fuera del tambor / vehículo apagado)." },
  { id: "batt_neg", label: "Borne negativo (-) de batería 12 V desconectado y aislado con trapo seco." },
  { id: "wait_10m", label: "Espera mínima de 10 minutos cumplida para descarga de capacitores SRS." },
  { id: "no_dmm", label: "Confirmado: NO medir continuidad ni resistencia con multímetro sobre pines del inflador." },
  { id: "clear_zone", label: "Cara y cuerpo fuera de la zona de despliegue del torpedo del acompañante." },
];

const MANUAL_SECTIONS = {
  app: [
    {
      id: "app-modos",
      title: "1. Modos de operación y Conexión Wi-Fi en Windows (ELM327 económico)",
      keywords: "simulador wifi elm327 192.168.0.10 192.168.0.11 255.255.255.0 35000 23 koeo conectar desconectar dhcp firewall ncpa.cpl test-netconnection ping v-link wifi_obdii red publica",
      actions: [],
      html: `
        <p>La barra superior ofrece dos modos en el selector <code>Modo de conexión</code>:</p>
        <ul>
          <li><b>Simulador Kicks 2022:</b> Permite practicar todas las pantallas en tu PC sin estar en el auto. Incluye <code>B0010-13</code> simulado y botones de prueba (<code>Simular Ficha OK / Falla</code>).</li>
          <li><b>ELM327 WiFi (Auto Real):</b> Se conecta por TCP al adaptador en <code>192.168.0.10</code> puerto <code>35000</code> (configurables).</li>
        </ul>

        <h4>Secuencia exacta de conexión offline (4 pasos con verificación)</h4>
        <ol>
          <li>Enchufa el ELM327 al puerto OBD-II del Kicks y pon contacto en <b>KOEO (Contacto ON, motor apagado)</b>.<br/>
          <i>Verificación:</i> el LED rojo de alimentación del adaptador queda encendido fijo.</li>
          <li>Conecta el Wi-Fi de Windows a la red del adaptador (<code>WiFi_OBDII</code>, <code>OBDII</code>, <code>V-LINK</code> o similar, usualmente abierta sin clave).<br/>
          <i>Verificación:</i> Windows muestra <b>"Conectado, sin internet"</b>.</li>
          <li>Ejecuta <code>start.bat</code> y abre la app local en el navegador (funciona <b>100 % offline</b>, sin necesitar internet).</li>
          <li>Selecciona modo <b>ELM327 WiFi (Auto Real)</b> (<code>192.168.0.10</code>, puerto <code>35000</code>) y presiona <b>Conectar</b>.<br/>
          <i>Verificación:</i> la app enlaza y lee tensión de batería coherente (<code>~12.0–12.6 V</code> en contacto).</li>
        </ol>

        <h4>Solución a los 3 problemas típicos en Windows con ELM327 económico</h4>
        <p><b>A. El adaptador no entrega IP (sin servidor DHCP — el caso más común en clones económicos):</b></p>
        <p>Configura <b>IP manual por red Wi-Fi</b> en Windows 10/11 (así queda guardada solo para la red del escáner y no rompe el Wi-Fi de casa):</p>
        <ol>
          <li>Ve a <b>Configuración → Red e internet → Wi-Fi → Propiedades de la red del ELM327</b>.</li>
          <li>En <b>Asignación de IP</b>, haz clic en <b>Editar</b> y elige <b>Manual</b>.</li>
          <li>Activa <b>IPv4</b> y carga exactamente:
            <ul>
              <li><b>Dirección IP:</b> <code>192.168.0.11</code></li>
              <li><b>Máscara de subred (o longitud de prefijo):</b> <code>255.255.255.0</code> (o prefijo <code>24</code>)</li>
              <li><b>Puerta de enlace:</b> <code>192.168.0.10</code></li>
              <li><b>DNS:</b> dejar vacío (o <code>192.168.0.10</code> si Windows exige un valor)</li>
            </ul>
          </li>
          <li>Guarda y reconecta al Wi-Fi del escáner.</li>
        </ol>
        <p><i>Nota de higiene:</i> si alguien lo configuró desde el Panel de Control viejo (<code>ncpa.cpl</code>) sobre el adaptador general en lugar de por red, recuerda volverlo a <b>Obtener una dirección IP automáticamente (DHCP)</b> al terminar para recuperar internet en casa.</p>

        <p><b>B. Windows te desconecta solo y vuelve al Wi-Fi de tu casa:</b></p>
        <p>Al detectar <i>"sin internet"</i>, Windows suele saltar automáticamente a la red doméstica si llega señal al garage. Solución: destilda temporalmente <b>Conectar automáticamente</b> en la red Wi-Fi de casa mientras realizas el diagnóstico (y vuelve a tildarla al terminar).</p>

        <p><b>C. Bloqueo del Firewall de Windows (Red pública):</b></p>
        <p>Windows clasifica la red del ELM327 como <b>Red pública</b>. Si aparece el aviso del Firewall al iniciar la app o conectar, permite el acceso para <b>Python</b> para habilitar tráfico saliente al puerto TCP <code>35000</code>.</p>

        <h4>Comprobación rápida de red antes de usar la app (diagnóstico en 10 segundos)</h4>
        <p>Comandos opcionales en PowerShell para confirmar enlace de red (sin enviar comandos al auto):</p>
        <div class="manual-code-wrap">
          <button type="button" class="btn btn-ghost btn-copy-code" data-copy-target="psNetCheckCode">Copiar comandos</button>
          <pre id="psNetCheckCode" class="manual-code">ping 192.168.0.10
Test-NetConnection -ComputerName 192.168.0.10 -Port 35000</pre>
        </div>
        <ul>
          <li><code>ping 192.168.0.10</code> confirma capa IP.</li>
          <li><code>Test-NetConnection -ComputerName 192.168.0.10 -Port 35000</code> confirma que el puerto TCP del ELM327 responde <code>TcpTestSucceeded : True</code>.</li>
          <li>Si <code>ping</code> responde pero el puerto <code>35000</code> falla, algunos adaptadores alternativos usan el puerto <code>23</code> (verifica en la etiqueta del dispositivo si aplica).</li>
        </ul>
      `,
    },
    {
      id: "app-primera-sesion",
      title: "2. Protocolo de Primera Sesión (100% Solo Lectura)",
      keywords: "primera sesion descubrir bus can 752 772 744 764 can_profile inspeccion profunda f190 f187 diff 19 04 19 06",
      actions: [
        { label: "Ir a Escáner / Inspección Profunda", tab: "modules", focusId: "btnDiscoverCan" },
        { label: "Ir a Comparador Diff", tab: "modules", focusId: "btnRunDiff" },
      ],
      html: `
        <p><b>Regla de oro:</b> antes de tocar cables o intentar borrar fallas (<code>14 FF FF FF</code>), captura toda la evidencia intacta porque el borrado destruye los registros <code>19 04</code> y <code>19 06</code>.</p>
        <ol>
          <li><b>Confirmar par CAN real del SRS:</b> En la pestaña <b>Módulos y Airbag (UDS)</b>, presiona <b>Descubrir Bus CAN (Solo Lectura)</b>. Barre <code>0x740–0x75F</code>, <code>770/778</code> y <code>0x7E0–0x7E7</code> usando únicamente <code>3E 00</code> y <code>22 F1xx</code>. En arquitectura Alliance suele responder <code>752 / 772</code> para SRS y <code>744 / 764</code> para HVAC. Haz clic en <b>Fijar como SRS</b> en el par confirmado; queda guardado automáticamente en <code>data/can_profile.json</code>.</li>
          <li><b>Inspección Profunda SRS:</b> Presiona <b>Inspección Profunda SRS</b> (<code>/api/nissan/srs/deep-inspect</code>). Compara el <b>VIN del ECM</b> (OBD <code>09 02</code>) contra el <b>VIN guardado en la central SRS</b> (<code>22 F1 90</code>) y anota el <b>Número de Pieza</b> (<code>22 F1 87</code>) y proveedor (<code>22 F1 8A</code>).</li>
          <li><b>Captura Base #1:</b> Presiona <b>Exportar Crudo JSON</b> y <b>Exportar Crudo CSV</b>.</li>
          <li><b>Ciclo de ignición:</b> Pon llave en <code>OFF</code> durante 30 segundos, vuelve a <code>ON</code> (KOEO) y ejecuta nuevamente <b>Inspección Profunda SRS</b> → <b>Captura Base #2</b>.</li>
          <li><b>Comparar bytes empíricamente:</b> Carga <code>19 06</code> (o <code>19 04</code>) de ambas capturas en el <b>Comparador Forense Byte-a-Byte (Diff)</b> y presiona <b>Comparar Bytes (Diff)</b> para ver qué offsets incrementan <code>+1</code> (contadores candidatos) o cambian con la tensión, sin asumir formatos no verificados.</li>
        </ol>
      `,
    },
    {
      id: "app-dtc-bits",
      title: "3. Interpretación de DTC, FTB y los 8 bits de estado ISO 14229",
      keywords: "b0010 13 ftb 11 12 13 1a status byte testfailed confirmed pending 19 0a",
      actions: [
        { label: "Ir a Inspección Profunda", tab: "modules", focusId: "btnDeepSrs" },
      ],
      html: `
        <p>El código <code>B0010-13</code> (bytes UDS <code>80 10 13</code>) corresponde a <i>Passenger Frontal Stage 1 Deployment Control — Circuit Open</i>.</p>
        <table class="did-table">
          <thead><tr><th>FTB (hex)</th><th>Significado estándar ISO 15031-6 / SAE J2012</th></tr></thead>
          <tbody>
            <tr><td><code>11</code></td><td>Cortocircuito a masa (<i>Circuit Short To Ground</i>)</td></tr>
            <tr><td><code>12</code></td><td>Cortocircuito a batería / positivo (<i>Circuit Short To Battery</i>)</td></tr>
            <tr><td><code>13</code></td><td><b>Circuito abierto</b> (<i>Circuit Open</i> — ficha floja, pin retraído o cable cortado)</td></tr>
            <tr><td><code>1A</code></td><td>Resistencia del circuito por debajo del umbral</td></tr>
          </tbody>
        </table>
        <p style="margin-top:10px;"><b>Lectura práctica de los 8 bits de estado (máscara <code>19 0A</code> y <code>19 02</code>):</b></p>
        <ul>
          <li><code>TestFailed = 1</code> (bit <code>0x01</code>): <b>Falla activa ahora mismo</b>. Mientras esté en <code>1</code>, borrar la memoria solo apaga la luz ~1–2 s.</li>
          <li><code>TestFailed = 0</code> con <code>ConfirmedDTC = 1</code> (bit <code>0x08</code>): El circuito <b>cerró bien en este chequeo</b> y la falla quedó solo como histórica. Este es el momento válido para borrar.</li>
          <li><code>WarningIndicatorRequested</code> (bit <code>0x80</code>): La central solicita mantener encendido el testigo rojo del tablero.</li>
          <li><code>TestNotCompletedSinceLastClear</code> (<code>0x10</code>) y <code>TestFailedSinceLastClear</code> (<code>0x20</code>): Indican si el autodiagnóstico ya corrió después de un borrado.</li>
        </ul>
      `,
    },
    {
      id: "app-wiggle",
      title: "4. Uso del Monitor SRS en Vivo (Wiggle Test)",
      keywords: "monitor srs wiggle test linea de tiempo testfailed pausa telemetria eventos",
      actions: [
        { label: "Abrir Monitor SRS", tab: "modules", focusId: "btnStartSrsMon" },
      ],
      html: `
        <ol>
          <li>Marca primero la casilla obligatoria de confirmación de seguridad física arriba de la pestaña <b>Módulos y Airbag (UDS)</b>.</li>
          <li>Presiona <b>Iniciar Monitor SRS</b>. La app llama automáticamente a <code>POST /api/telemetry/pause</code> para pausar el WebSocket <code>/ws/telemetry</code> y evitar contención o cambios constantes de cabecera en el ELM327 WiFi. Al presionar <b>Detener Monitor</b>, la telemetría se reanuda.</li>
          <li>El gráfico muestra en tiempo real la serie de <code>TestFailed</code> (<code>1</code> arriba = falla activa; <code>0</code> abajo = circuito OK).</li>
          <li>Usa los botones de marcadores físicos (<b>Marcar: Moví guantera</b>, <b>Marcar: Toqué mazo</b>, <b>Marcar: Ciclo IGN</b>) para dejar marcas verticales en la línea de tiempo.</li>
          <li><b>Clasificación automática:</b> <i>Activa constante</i> (siempre <code>1</code>), <i>Intermitente</i> (muestra cantidad de transiciones entre <code>1</code> y <code>0</code>) o <i>Circuito OK constante</i> (siempre <code>0</code>).</li>
          <li><b>Importante:</b> Muchas centrales SRS retienen <code>TestFailed = 1</code> durante todo el ciclo de encendido. Si modificaste un conector con batería desconectada, debes hacer un ciclo completo <code>OFF → ON (~7 s autotest)</code> para que la central re-evalúe.</li>
        </ol>
      `,
    },
    {
      id: "app-guard",
      title: "5. Borrado Seguro (14 FF FF FF) y Escudo srs_guard",
      keywords: "14 ff ff ff srs_guard 7f 14 22 7f 14 33 7f xx 78 srs_audit.jsonl consola",
      actions: [
        { label: "Ir a Reseteos y Reparación", tab: "service", focusId: "btnClearSrs" },
        { label: "Ir a Consola AT / UDS", tab: "console", focusId: "consoleInput" },
      ],
      html: `
        <ul>
          <li><b>Por qué no borrar con <code>TestFailed = 1</code>:</b> Además de que la luz volverá a encenderse sola, <code>14 FF FF FF</code> borra el Freeze Frame (<code>19 04</code>) y contadores (<code>19 06</code>) que sirven como prueba técnica.</li>
          <li><b>Doble confirmación:</b> Tanto en <b>Borrar SRS Ahora</b> como en <b>Intentar Borrar SRS / Airbag</b> (pestaña <b>Reseteos y Reparación</b>), el backend exige explícitamente <code>confirm_srs_clear=true</code>; sin ese parámetro devuelve HTTP <code>400</code>.</li>
          <li><b>Respuestas negativas UDS frecuentes:</b>
            <ul>
              <li><code>7F 14 22</code> (<i>ConditionsNotCorrect</i>): Motor en marcha (RPM &gt; 0), velocidad &gt; 0 o voltaje de batería bajo (&lt; 11.8 V).</li>
              <li><code>7F 14 33</code> (<i>SecurityAccessDenied</i>): La central bloqueó la escritura o exige acceso de seguridad/gateway.</li>
              <li><code>7F xx 78</code> (<i>ResponsePending</i>): El módulo pidió tiempo extra; el cliente espera automáticamente hasta 5 tramas <code>78</code> consecutivas (techo ~20 s).</li>
            </ul>
          </li>
          <li><b>Protección de <code>backend/srs_guard.py</code>:</b> Bloquea por código hacia IDs SRS los servicios <code>2E</code>, <code>2F</code>, <code>31</code>, <code>34/36/37</code>, <code>27</code>, <code>11</code>, <code>10 02</code> y cualquier <code>22</code> fuera de <code>F180–F19F</code>, tanto en API como en la <b>Consola AT / UDS</b> (donde normaliza espacios, minúsculas y ceros como <code>at sh 0752</code> y restaura <code>7DF</code> en <code>finally</code>).</li>
          <li><b>Auditoría y Consola Directa:</b> Todo intento permitido o bloqueado hacia SRS queda registrado en <code>logs/srs_audit.jsonl</code>. El checkbox <b>Modo avanzado consola</b> desbloquea comandos bajo tu estricta responsabilidad y queda logueado como <code>ALLOWED_ADVANCED</code>.</li>
        </ul>
      `,
    },
    {
      id: "app-constancia",
      title: "6. Constancia Técnica Forense (.txt) y Exportaciones",
      keywords: "constancia txt json csv export informe concesionario verificado no verificado",
      actions: [
        { label: "Ir a Exportar Constancia", tab: "modules", focusId: "btnExportSrsReport" },
      ],
      html: `
        <p>Presionando <b>Exportar Constancia (.txt)</b> se genera el informe forense desde <code>POST /api/nissan/srs/report</code>, incluyendo:</p>
        <ul>
          <li>Comparación automática de <b>VIN ECM vs. VIN SRS (<code>22 F1 90</code>)</b>, canal CAN confirmado, voltaje y estado KOEO.</li>
          <li>DTC + FTB + los <b>8 bits de estado</b> + tramas crudas <code>19 02</code>, <code>19 0A</code>, <code>19 03</code>, <code>19 04</code> y <code>19 06</code>.</li>
          <li>Resumen de línea de tiempo del Monitor SRS (muestras, transiciones, clasificación y eventos marcados).</li>
          <li>Separación explícita entre lecturas <code>[VERIFICADO]</code> e incógnitas <code>[NO VERIFICADO]</code> para presentar en concesionario oficial o taller.</li>
        </ul>
      `,
    },
  ],
  physical: [
    {
      id: "phys-herramientas",
      title: "1. Checklist de herramientas e insumos necesarios",
      keywords: "herramientas tubo 10mm phillips ph2 limpiacontactos wd40 resistencia 2.2 multimetro",
      requiresSafetyAck: false,
      actions: [],
      html: `
        <ul>
          <li>Llave o tubo de <b>10 mm</b> (para desconectar el borne negativo de la batería 12 V).</li>
          <li>Destornillador <b>Phillips PH2</b>.</li>
          <li>Espátula plástica fina o tarjeta plástica rígida (para destrabar la tapa lateral sin marcar el tablero).</li>
          <li>Linterna frontal o de mano con buena intensidad.</li>
          <li><b>Limpiacontactos electrónico de secado rápido sin residuo aceitoso</b>. <span class="warn-inline">PROHIBIDO usar WD-40 común ni lubricantes aceitosos</span> (dejan película aislante y atrapan polvo).</li>
          <li>Cinta aisladora de tela automotriz (solo si hiciera falta ordenar o proteger un tramo de ramal).</li>
          <li>Cámara del celular para <b>sacar foto antes de tocar nada</b>.</li>
          <li><i>Opcional (solo para pruebas de aislamiento descritas en la sección 6):</i> resistencia fija de <b>2.2 Ω (1/4 W o 1/2 W)</b> y multímetro digital.</li>
        </ul>
      `,
    },
    {
      id: "phys-desenergizacion",
      title: "2. Protocolo de desenergización obligatoria (10 minutos)",
      keywords: "bateria negativo 10 minutos desenergizar capacitores off",
      requiresSafetyAck: true,
      actions: [
        { label: "Hacer Captura Base Previa", tab: "modules", focusId: "btnDeepSrs" },
      ],
      html: `
        <ol>
          <li>Antes de apagar todo, asegúrate de haber ejecutado <b>Inspección Profunda SRS</b> y exportado la captura base.</li>
          <li>Coloca la llave de encendido en <b>OFF</b> y retírala del tambor (o aléjala si es llave presencial).</li>
          <li>Abre el capot y con tubo/llave de 10 mm desconecta el <b>borne negativo (-) de la batería de 12 V</b>. Aíslalo con un trapo seco o bolsa gruesa para que no haga contacto accidental con el borne ni con la carrocería.</li>
          <li><b>Espera mínimo 10 minutos</b> reloj antes de tocar cualquier conector amarillo del sistema SRS (tiempo de descarga de los capacitores de reserva de la central).</li>
          <li>Antes de acercar herramientas al tablero, verifica ausencia total de tensión (luces interiores y tablero completamente apagados).</li>
        </ol>
      `,
    },
    {
      id: "phys-acceso",
      title: "3. Acceso físico al módulo y ficha del airbag del acompañante (Kicks P15)",
      keywords: "guantera tapa lateral 6 tornillos torpedo airbag acompañante conector amarillo",
      requiresSafetyAck: true,
      actions: [],
      html: `
        <ol>
          <li>Abre la puerta del acompañante y usa la espátula plástica para retirar suavemente la <b>tapa plástica lateral derecha del torpedo</b>.</li>
          <li>Ubica y retira los <b>6 tornillos</b> que fijan el conjunto completo de la guantera:
            <ul>
              <li>2 tornillos inferiores ocultos en el borde bajo.</li>
              <li>2 tornillos junto al pestillo superior (visibles al abrir la tapa de la guantera).</li>
              <li>2 tornillos en los extremos superiores del marco.</li>
            </ul>
          </li>
          <li>Extrae el conjunto de la guantera en línea recta hacia atrás (desenganchando cualquier luz/ficha si tu versión la trae).</li>
          <li>Con linterna, mira hacia la parte superior detrás de la guantera: verás la base metálica del <b>módulo de airbag frontal del acompañante</b>, la ficha amarilla del lazo Etapa 1 y el mazo corrugado/encintado amarillo que baja hacia la consola central.</li>
          <li><b><code>[VERIFICAR EN EL VEHÍCULO]</code>:</b> Sin el esquema eléctrico oficial (<code>SRC.pdf</code>) para tu VIN Mercosur 2022, no está verificado si existe un conector intermedio de paso entre el mazo del tablero y el sub-ramal del airbag. Al bajar la guantera, sigue visualmente todo el recorrido del cableado amarillo hasta la zona de la consola central.</li>
        </ol>
      `,
    },
    {
      id: "phys-inspeccion",
      title: "4. Inspección de conectores, seguro CPA y limpieza de contactos",
      keywords: "cpa shorting bar pines retraidos doblados oxido sulfatacion pin drag limpiacontactos",
      requiresSafetyAck: true,
      actions: [],
      html: `
        <ol>
          <li><b>Foto previa obligatoria:</b> Toma una foto nítida de cómo está calzada la ficha amarilla y la posición exacta del seguro CPA antes de tocarla.</li>
          <li><b>Seguro secundario CPA (<i>Connector Position Assurance</i>):</b> Verifica si ya estaba levantado o mal calzado. Para destrabarlo, desliza la traba suavemente en su guía sin palanquear ni forzar (es plástico delgado y se quiebra con facilidad). Al desconectar la ficha amarilla, recuerda que el conector del inflador integra una <b>barra interna de cortocircuito (<i>shorting bar</i>)</b> de seguridad que une sus pines al desconectarse.</li>
          <li><b>Inspección minuciosa de terminales y cables:</b>
            <ul>
              <li><b>Pines retraídos o hundidos</b> hacia atrás dentro del cuerpo plástico de la ficha.</li>
              <li><b>Pines doblados</b> o fuera de eje.</li>
              <li><b>Óxido, sulfatación verdosa/blanca o rastros de humedad</b> (zona crítica por cercanía con la caja evaporadora del aire acondicionado y tapa de filtro de habitáculo).</li>
              <li><b>Pérdida de tensión del terminal hembra (<i>pin drag</i>)</b> o contacto flojo.</li>
              <li><b>Cables mordidos, rozados</b> contra filos metálicos del tablero o empalmes no originales (instalaciones previas de alarma/rastreador).</li>
            </ul>
          </li>
          <li><b>Limpieza y reasentamiento seguro:</b>
            <ul>
              <li>Aplica un disparo breve de limpiacontactos electrónico de secado rápido <b>únicamente sobre la ficha del cableado del vehículo</b> (evita mojar el cuerpo del inflador).</li>
              <li>Espera al menos <b>2 minutos reales</b> hasta evaporación total.</li>
              <li>Inserta la ficha en línea recta hasta escuchar/sentir el <b>clic nítido</b> de traba principal.</li>
              <li>Empuja el seguro secundario <b>CPA completamente al ras</b> hasta su tope.</li>
              <li>Realiza una prueba suave de tracción tomando <b>la carcasa plástica</b> de la ficha (nunca tires de los cables).</li>
            </ul>
          </li>
        </ol>
      `,
    },
    {
      id: "phys-wiggle-vivo",
      title: "5. Protocolo de prueba en vivo y Wiggle Test (sin rearmar la guantera)",
      keywords: "wiggle test prueba vivo ciclo contacto off on monitor srs rearmar guantera",
      requiresSafetyAck: true,
      actions: [
        { label: "Abrir Monitor SRS", tab: "modules", focusId: "btnStartSrsMon" },
      ],
      html: `
        <ol>
          <li>Con la guantera todavía desmontada (para acceso visual), mantén <b>cara y cuerpo completamente fuera de la zona de despliegue</b> del airbag del acompañante.</li>
          <li>Reconecta y ajusta el borne negativo (<code>-</code>) de la batería 12 V.</li>
          <li>Pon la llave en contacto <b>ON (KOEO, motor apagado)</b> y espera ~7 segundos del autotest del tablero.</li>
          <li>Abre la pestaña <b>Módulos y Airbag (UDS)</b> → marca la casilla de seguridad → presiona <b>Iniciar Monitor SRS</b>.</li>
          <li><b>Criterio de verificación:</b>
            <ul>
              <li>Si <code>TestFailed</code> pasó de <code>1 → 0</code> (banner verde <b>CIRCUITO OK AHORA</b>), presiona <b>Borrar SRS Ahora</b> (confirmando <code>14 FF FF FF</code>).</li>
              <li>Con el gráfico de línea de tiempo corriendo, mueve <b>muy suavemente</b> el mazo visible sin tironear conectores y presiona <b>Marcar: Moví guantera</b> / <b>Marcar: Toqué mazo</b> para ver si aparece algún pico a <code>1</code>.</li>
              <li>Realiza <b>2 ciclos completos</b>: llave <code>OFF</code> → esperar 15 s → llave <code>ON</code> (KOEO) y verifica que el testigo rojo del tablero apague tras ~7 s y <code>TestFailed</code> siga clavado en <code>0</code>.</li>
            </ul>
          </li>
          <li>Recién si pasa ambos ciclos en <code>0</code> sin testigo, vuelve a armar la guantera y la tapa lateral.</li>
        </ol>
      `,
    },
    {
      id: "phys-aislamiento",
      title: "6. Árbol de decisión y pruebas manuales de aislamiento",
      keywords: "caso a caso b caso c resistencia 2.2 ohm continuidad multimetro arnes central srs",
      requiresSafetyAck: true,
      actions: [
        { label: "Abrir Monitor SRS", tab: "modules", focusId: "btnStartSrsMon" },
        { label: "Ir a Comparador Diff", tab: "modules", focusId: "btnRunDiff" },
      ],
      html: `
        <div class="danger-box">
          <b>ADVERTENCIA ROJA — PRUEBA CON RESISTENCIA DE 2.2 Ω Y MULTÍMETRO:</b><br/>
          • <b>JAMÁS</b> conectes un multímetro/óhmetro sobre los pines del inflador del airbag.<br/>
          • La resistencia de prueba de <b>2.2 Ω</b> se coloca <b>únicamente del lado del conector del cableado del vehículo</b> (nunca en el airbag), solo para diagnóstico estático con el auto detenido, y <b>JAMÁS debe quedar colocada para circular</b> (dejaría al acompañante sin airbag).
        </div>

        <h4>Caso A — Pasó a <code>TestFailed = 0</code> pero vuelve a <code>1</code> al tocar/mover el cable o la ficha</h4>
        <p>Indica falso contacto mecánico real por <i>pin drag</i> (terminal hembra abierto/fatigado) o hilo de cobre cortado dentro de la aislación. Limpiar no alcanza: requiere reparación/reemplazo profesional del terminal o tramo de ficha bajo procedimiento SRS.</p>

        <h4>Caso B — Sigue clavado en <code>TestFailed = 1</code> tras reasentar la ficha</h4>
        <ol>
          <li><b>Prueba temporal con resistencia de 2.2 Ω (separar airbag vs. arnés/central):</b>
            <ul>
              <li>Llave <code>OFF</code>, desconecta borne negativo y espera <b>10 minutos</b>.</li>
              <li>Desconecta la ficha amarilla del inflador e inserta con extrema delicadeza las patas de la resistencia de <b>2.2 Ω</b> en las cavidades del conector del <b>arnés del vehículo</b> (sin ensanchar ni deformar los terminales hembra).</li>
              <li>Fuera de la zona de despliegue, reconecta batería, pon contacto <code>ON</code> (~7 s), lee en Monitor SRS y prueba borrar si pasó a <code>0</code>:
                <ul>
                  <li>Si <code>TestFailed</code> baja a <code>0</code> y borra: el arnés y la central SRS están sanos; el fallo está en el <b>módulo de airbag del acompañante</b>.</li>
                  <li>Si sigue en <code>1</code>: el inflador queda descartado; pasa a medir continuidad del arnés.</li>
                </ul>
              </li>
              <li>Retira inmediatamente la resistencia de 2.2 Ω tras esta prueba (con batería desconectada 10 min).</li>
            </ul>
          </li>
          <li><b>Medición de continuidad y aislamiento del arnés (con AMBOS extremos desconectados):</b>
            <ul>
              <li>Con batería desconectada (&gt; 10 min) y ficha amarilla del airbag desconectada, accede también a la <b>central SRS en el túnel central</b> (debajo de la consola central) y desconecta su ficha principal.</li>
              <li>Recién con <b>ambos extremos sueltos</b> (airbag fuera del circuito y central SRS desconectada), mide con multímetro digital:
                <ul>
                  <li><b>Continuidad extremo a extremo</b> en cada uno de los dos conductores del lazo AS1: esperado <b>≤ 1.0 Ω</b>.</li>
                  <li><b>Aislamiento</b> de cada conductor contra masa/chasis y contra <code>+12 V</code>: esperado <b>circuito abierto (OL / infinito)</b>, sin derivación ni corto entre sí.</li>
                </ul>
              </li>
              <li><code>[VERIFICAR EN EL VEHÍCULO]</code>: la asignación exacta de cavidades/colores en el conector de la central SRS sin el diagrama <code>SRC.pdf</code> del VIN debe confirmarse visualmente siguiendo el par trenzado desde el mazo o con documentación oficial Nissan.</li>
              <li>Si el arnés mide <b>≤ 1.0 Ω</b> y aislado, y los pines de la central tienen buena retención mecánica, recién entonces la sospecha recae en la <b>central SRS</b>.</li>
            </ul>
          </li>
        </ol>

        <h4>Caso C — Error <code>7F 14 22</code> o <code>7F 14 33</code> al intentar borrar con <code>TestFailed = 0</code></h4>
        <ul>
          <li><code>7F 14 22</code>: Verifica voltaje de batería (&gt; <code>11.8 V</code>), motor completamente detenido (<code>RPM = 0</code>), y haz un ciclo <code>OFF 30 s → ON</code> antes de reintentar.</li>
          <li><code>7F 14 33</code>: La central SRS denegó acceso de seguridad al comando <code>14</code> por ELM327. Guarda captura JSON/CSV + constancia <code>.txt</code> para atención con Consult-III+ o reclamo en concesionario.</li>
        </ul>
      `,
    },
    {
      id: "phys-registro",
      title: "7. Registro de hallazgos de campo",
      keywords: "fotos evidencia guardar captura constancia archivo reclamo concesionario",
      requiresSafetyAck: false,
      actions: [
        { label: "Ir a Exportar Constancia", tab: "modules", focusId: "btnExportSrsReport" },
      ],
      html: `
        <p>Conserva ordenados estos respaldos antes de llevar el auto al concesionario o cerrar la reparación:</p>
        <ul>
          <li>Foto inicial de la ficha amarilla del acompañante y su traba CPA antes de manipularla (y foto de cualquier pin retraído, óxido o cable rozado).</li>
          <li><b>Captura Base #1</b> y <b>Captura Base #2</b> exportadas en <b>JSON</b> y <b>CSV</b>.</li>
          <li>Resultado del <b>Comparador Diff</b> sobre <code>19 04</code> / <code>19 06</code>.</li>
          <li><b>Constancia Forense (.txt)</b> previa y posterior a la intervención, incluyendo el resumen del Monitor SRS.</li>
        </ul>
      `,
    },
  ],
};

function loadSafetyChecklistState() {
  try {
    const raw = localStorage.getItem(SRS_CHECKLIST_STORAGE_KEY);
    return raw ? JSON.parse(raw) : {};
  } catch (_) {
    return {};
  }
}

function saveSafetyChecklistState(stateObj) {
  try {
    localStorage.setItem(SRS_CHECKLIST_STORAGE_KEY, JSON.stringify(stateObj));
  } catch (_) {}
}

function jumpToAppTarget(tabName, focusId) {
  const tabBtn = document.querySelector(`.tab[data-tab="${tabName}"]`);
  if (tabBtn) tabBtn.click();
  if (focusId) {
    setTimeout(() => {
      const el = document.getElementById(focusId);
      if (el) {
        el.scrollIntoView({ behavior: "smooth", block: "center" });
        el.focus?.();
      }
    }, 80);
  }
}

function initManualsUI() {
  const root = document.getElementById("tab-manuals");
  if (!root) return;

  let activeSubtab = "app";
  let searchQuery = "";
  let checklistState = loadSafetyChecklistState();

  function renderChecklistHtml() {
    const allChecked = SAFETY_CHECKLIST_ITEMS.every((it) => Boolean(checklistState[it.id]));
    const itemsHtml = SAFETY_CHECKLIST_ITEMS.map((it) => {
      const checked = checklistState[it.id] ? "checked" : "";
      return `
        <label class="safety-check-item">
          <input type="checkbox" class="manual-safety-chk" data-chk-id="${it.id}" ${checked} />
          <span>${it.label}</span>
        </label>`;
    }).join("");

    return `
      <div class="safety-banner manual-safety-sticky">
        <div class="action-banner" style="margin-bottom:8px;">
          <div>
            <strong>SEGURIDAD PIROTÉCNICA OBLIGATORIA (SRS / AIRBAG):</strong>
            Llave en <code>OFF</code>, desconectar borne negativo (<code>-</code>), <b>esperar mínimo 10 minutos</b>, <b>PROHIBIDO</b> usar multímetro sobre pines del inflador y mantener cara/cuerpo fuera de la zona de despliegue.
          </div>
          <button id="btnResetManualSafety" class="btn btn-ghost">Reiniciar checklist</button>
        </div>
        <div class="manual-checklist-grid">${itemsHtml}</div>
        <div class="manual-safety-status ${allChecked ? "ready" : "pending"}">
          ${
            allChecked
              ? "Checklist completo: condiciones previas de seguridad física confirmadas."
              : "Completa los 5 pasos antes de manipular fichas amarillas o realizar pruebas."
          }
        </div>
      </div>`;
  }

  function renderManuals() {
    const sections = MANUAL_SECTIONS[activeSubtab] || [];
    const q = searchQuery.trim().toLowerCase();
    const filtered = q
      ? sections.filter(
          (s) =>
            s.title.toLowerCase().includes(q) ||
            s.keywords.toLowerCase().includes(q) ||
            s.html.toLowerCase().includes(q)
        )
      : sections;

    const indexLinks = filtered
      .map((s) => `<a href="#${s.id}" class="manual-index-link" data-target="${s.id}">${s.title}</a>`)
      .join("");

    const bodyCards =
      filtered
        .map((s) => {
          const actionBtns = (s.actions || [])
            .map(
              (a) =>
                `<button class="btn btn-secondary btn-manual-jump" data-jump-tab="${a.tab}" data-jump-id="${a.focusId || ""}">${a.label}</button>`
            )
            .join("");
          return `
            <article id="${s.id}" class="card manual-article">
              <div class="action-banner" style="margin-bottom:8px;">
                <h3>${s.title}</h3>
                ${actionBtns ? `<div class="btn-group">${actionBtns}</div>` : ""}
              </div>
              <div class="manual-body">${s.html}</div>
            </article>`;
        })
        .join("") ||
      `<div class="card"><p>No hay secciones que coincidan con el término buscado.</p></div>`;

    const bodyEl = document.getElementById("manualsContentHost");
    if (!bodyEl) return;

    bodyEl.innerHTML = `
      ${activeSubtab === "physical" ? renderChecklistHtml() : ""}
      <div class="manual-layout">
        <aside class="manual-index card">
          <h4>Índice rápido</h4>
          <div class="manual-index-list">${indexLinks || "<span style='color:var(--muted);font-size:12px;'>Sin resultados</span>"}</div>
        </aside>
        <div class="manual-sections-col">${bodyCards}</div>
      </div>`;

    bodyEl.querySelectorAll(".manual-safety-chk").forEach((chk) => {
      chk.addEventListener("change", () => {
        checklistState[chk.dataset.chkId] = chk.checked;
        saveSafetyChecklistState(checklistState);
        renderManuals();
      });
    });

    const resetBtn = document.getElementById("btnResetManualSafety");
    if (resetBtn) {
      resetBtn.addEventListener("click", () => {
        checklistState = {};
        saveSafetyChecklistState(checklistState);
        renderManuals();
      });
    }

    bodyEl.querySelectorAll(".btn-manual-jump").forEach((btn) => {
      btn.addEventListener("click", () => jumpToAppTarget(btn.dataset.jumpTab, btn.dataset.jumpId));
    });

    bodyEl.querySelectorAll(".manual-index-link").forEach((lnk) => {
      lnk.addEventListener("click", (e) => {
        e.preventDefault();
        const target = document.getElementById(lnk.dataset.target);
        if (target) target.scrollIntoView({ behavior: "smooth", block: "start" });
      });
    });

    bodyEl.querySelectorAll(".btn-copy-code").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const pre = document.getElementById(btn.dataset.copyTarget);
        if (!pre) return;
        try {
          await navigator.clipboard.writeText(pre.textContent);
          const old = btn.textContent;
          btn.textContent = "Copiado ✓";
          setTimeout(() => (btn.textContent = old), 1500);
        } catch (_) {}
      });
    });
  }

  root.querySelectorAll(".manual-subtab").forEach((btn) => {
    btn.addEventListener("click", () => {
      root.querySelectorAll(".manual-subtab").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      activeSubtab = btn.dataset.subtab;
      renderManuals();
    });
  });

  const searchInput = document.getElementById("manualsSearch");
  if (searchInput) {
    searchInput.addEventListener("input", () => {
      searchQuery = searchInput.value;
      renderManuals();
    });
  }

  const printBtn = document.getElementById("btnPrintManual");
  if (printBtn) {
    printBtn.addEventListener("click", () => window.print());
  }

  renderManuals();
}

document.addEventListener("DOMContentLoaded", initManualsUI);
