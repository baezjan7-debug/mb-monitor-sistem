# MB Electronics — Network Monitor
## Guía de Instalación y Uso

---

## ¿QUÉ ES ESTE SISTEMA?

Un sistema de monitoreo de red que te permite ver desde tu dashboard en internet
si las computadoras de tus clientes están online u offline, y recibir alertas
cuando alguna se desconecta.

```
PC del cliente (mb_agent.py)
        │
        │  ping a los equipos seleccionados
        │  reporta a Firebase (internet)
        ▼
   Firebase Realtime Database
        │
        ▼
   Tu Dashboard (mb-monitor.vercel.app)
   → ves todo en tiempo real
```

---

## ARCHIVOS INCLUIDOS

| Archivo                     | Descripción                              |
|-----------------------------|------------------------------------------|
| index.html                  | Tu dashboard web (sube a Vercel)         |
| vercel.json                 | Configuración para Vercel                |
| mb_agent.py                 | Agente que va en la PC del cliente       |
| install_agent_windows.bat   | Instalador automático para Windows       |
| install_agent_linux.sh      | Instalador automático para Linux         |

---

## PASO 1 — Subir el Dashboard a Vercel

1. Ve a github.com → inicia sesión o crea cuenta gratis
2. Clic en "New repository"
   - Nombre: mb-network-monitor
   - Visibilidad: Private
   - Clic "Create repository"
3. Sube los archivos index.html y vercel.json al repo
   - Clic en "Add file" → "Upload files"
4. Ve a vercel.com → inicia sesión con tu cuenta de GitHub
5. Clic en "Add New Project" → selecciona el repo mb-network-monitor
6. Clic en "Deploy"
7. Vercel te dará una URL pública, ejemplo:
   https://mb-network-monitor.vercel.app

Esa URL es tu dashboard — guárdala.

---

## PASO 2 — Conectar el Dashboard a Firebase

1. Abre tu dashboard en el navegador
2. Verás un banner amarillo:
   "Último paso: pega la Database URL de Firebase"
3. Pega esta URL:
   https://mb-electronics-monitor-default-rtdb.firebaseio.com
4. Clic en "Conectar"
5. El banner desaparece y el dashboard queda conectado ✅

La URL se guarda automáticamente. Solo lo haces una vez.

---

## PASO 3 — Instalar el Agente en la PC del Cliente

Copia a la PC del cliente: mb_agent.py + install_agent_windows.bat (o .sh)

EN WINDOWS:
1. Instala Python desde python.org/downloads
   ⚠ IMPORTANTE: Marca "Add Python to PATH" durante la instalación
2. Clic derecho en install_agent_windows.bat → "Ejecutar como administrador"
3. El instalador hace todo automáticamente

EN LINUX:
1. Abre terminal y ejecuta:
   chmod +x install_agent_linux.sh
   sudo bash install_agent_linux.sh

---

## PASO 4 — Asistente de Configuración (Primera Vez)

Al correr por primera vez, el agente te hace estas preguntas:

PASO 1/2 — Nombre del cliente:
  → Nombre del cliente: Optometry World Gurabo
  → Clave (Enter para auto-generar): [Enter]

PASO 2/2 — Selección de dispositivos:
  Muestra todos los equipos encontrados en la red:
  1   192.168.1.1    router.local
  2   192.168.1.10   PC-RECEPCION
  3   192.168.1.30   SERVIDOR
  → Selección: 2,3

  Luego pide nombres descriptivos:
  → Nombre para 192.168.1.10: PC Recepción
  → Nombre para 192.168.1.30: Servidor Principal

Después de esto los equipos aparecen en tu dashboard en 1-2 minutos.

---

## AGREGAR O QUITAR DISPOSITIVOS

En la PC del cliente, abre terminal en la carpeta del agente:

  python mb_agent.py --config

Opciones disponibles:
  1 — Re-escanear y editar lista
  2 — Agregar dispositivo por IP manualmente
  3 — Eliminar un dispositivo
  4 — Continuar sin cambios

---

## AGREGAR NUEVO CLIENTE

1. Copia los archivos a una PC de la red del nuevo cliente
2. Instala y corre el agente — te pedirá el nombre
3. Los equipos aparecen en el dashboard bajo ese cliente automáticamente

---

## SOLUCIÓN DE PROBLEMAS

Problema                          Solución
--------------------------------  -----------------------------------------
No aparecen equipos               Verifica que el agente tenga internet
Agente no inicia en Windows       Ejecutar install_agent_windows.bat como Admin
Dashboard no conecta              Verifica que Realtime Database esté en modo prueba
Equipo no aparece en el scan      Agrégalo con --config → opción 2
Ver log del agente                Abre mb_agent.log en la carpeta del agente

---

MB Electronics
(939) 579-1277 | Midean141@gmail.com
