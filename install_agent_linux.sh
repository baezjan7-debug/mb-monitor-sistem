#!/bin/bash
# ════════════════════════════════════════════════
#  MB Electronics — Instalador del Agente (Linux)
#  Corre como servicio systemd invisible
# ════════════════════════════════════════════════

set -e

AGENT_DIR="$(cd "$(dirname "$0")" && pwd)"
AGENT_PY="$AGENT_DIR/mb_agent.py"
SERVICE_NAME="mb-network-agent"
SERVICE_FILE="/etc/systemd/system/$SERVICE_NAME.service"
PYTHON_BIN=$(which python3)

echo ""
echo " ╔══════════════════════════════════════╗"
echo " ║   MB Electronics - Network Agent    ║"
echo " ║      Instalador Linux (systemd)      ║"
echo " ╚══════════════════════════════════════╝"
echo ""

# Verificar root
if [ "$EUID" -ne 0 ]; then
    echo "[ERROR] Ejecuta con sudo: sudo bash install_agent_linux.sh"
    exit 1
fi

# Verificar Python3
if ! command -v python3 &>/dev/null; then
    echo "[ERROR] Python3 no encontrado."
    echo "        Instala con: sudo apt install python3  (Debian/Ubuntu)"
    echo "                  o: sudo yum install python3  (CentOS/RHEL)"
    exit 1
fi

echo "[OK] Python3 encontrado: $PYTHON_BIN"
echo "[*]  Directorio del agente: $AGENT_DIR"

# Hacer ejecutable el script del agente
chmod +x "$AGENT_PY"

# Crear archivo de servicio systemd
echo "[*] Creando servicio systemd..."
cat > "$SERVICE_FILE" <<EOF
[Unit]
Description=MB Electronics Network Monitor Agent
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
ExecStart=$PYTHON_BIN $AGENT_PY
WorkingDirectory=$AGENT_DIR
Restart=always
RestartSec=30
StandardOutput=null
StandardError=null
# Correr como root para tener acceso a ping y arp
User=root

[Install]
WantedBy=multi-user.target
EOF

echo "[OK] Servicio creado en $SERVICE_FILE"

# Recargar systemd y habilitar servicio
systemctl daemon-reload
systemctl enable "$SERVICE_NAME"
systemctl start  "$SERVICE_NAME"

# Verificar estado
sleep 2
if systemctl is-active --quiet "$SERVICE_NAME"; then
    echo "[OK] Servicio activo y corriendo en background."
else
    echo "[WARN] El servicio no inició correctamente."
    echo "       Revisa con: sudo journalctl -u $SERVICE_NAME -n 20"
fi

echo ""
echo "══════════════════════════════════════════════"
echo " Instalación completada."
echo ""
echo " Comandos útiles:"
echo "   Ver estado:    sudo systemctl status $SERVICE_NAME"
echo "   Ver logs:      sudo journalctl -u $SERVICE_NAME -f"
echo "   Detener:       sudo systemctl stop $SERVICE_NAME"
echo "   Desinstalar:   sudo systemctl disable $SERVICE_NAME"
echo "                  sudo rm $SERVICE_FILE"
echo ""
echo " Log del agente: $AGENT_DIR/mb_agent.log"
echo "══════════════════════════════════════════════"
echo ""
