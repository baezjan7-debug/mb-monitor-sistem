#!/usr/bin/env python3
"""
MB Electronics — Network Monitor Agent v3
- Primera vez: pide nombre del cliente y selección de dispositivos
- Corre invisible luego como servicio
Compatible Windows y Linux.
"""

import os, sys, re, json, socket, platform, subprocess, time, logging, urllib.request
from datetime import datetime, timezone
from concurrent.futures import ThreadPoolExecutor, as_completed

# ─────────────────────────────────────────────
#  FIREBASE URL — ya configurado
# ─────────────────────────────────────────────
FIREBASE_URL  = "https://mb-electronics-monitor-default-rtdb.firebaseio.com"
SCAN_INTERVAL = 60
PING_TIMEOUT  = 1
MAX_WORKERS   = 80
CONFIG_FILE   = "mb_devices.json"
LOG_FILE      = "mb_agent.log"
# ─────────────────────────────────────────────

# Variables globales que se llenan desde config
CLIENT_NAME = ""
CLIENT_KEY  = ""

IS_WIN = platform.system() == "Windows"
if IS_WIN:
    os.system("color")

# ── COLORES ──
R="\033[91m"; G="\033[92m"; Y="\033[93m"; B="\033[94m"
C="\033[96m"; W="\033[97m"; DIM="\033[2m"; RST="\033[0m"; BLD="\033[1m"

def clr():
    os.system("cls" if IS_WIN else "clear")

def banner():
    print(f"""
{B}╔══════════════════════════════════════════════════╗
║        MB Electronics — Network Agent           ║
║              Monitor de Red Local               ║
╚══════════════════════════════════════════════════╝{RST}""")
    if CLIENT_NAME:
        print(f"  Cliente : {W}{CLIENT_NAME}{RST}  {DIM}({CLIENT_KEY}){RST}")
    print()

# ══════════════════════════════════════════════
#  CONFIG — guardar/cargar
# ══════════════════════════════════════════════
def load_config():
    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except:
            pass
    return {}

def save_config(cfg):
    with open(CONFIG_FILE, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2, ensure_ascii=False)

# ══════════════════════════════════════════════
#  NETWORK UTILS
# ══════════════════════════════════════════════
def local_ip():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80)); ip = s.getsockname()[0]; s.close(); return ip
    except:
        return "127.0.0.1"

def net_prefix(ip):
    return ".".join(ip.split(".")[:3])

def ping(ip):
    try:
        if IS_WIN:
            r = subprocess.run(["ping","-n","1","-w",str(PING_TIMEOUT*1000),ip],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                               timeout=PING_TIMEOUT+1)
        else:
            r = subprocess.run(["ping","-c","1","-W",str(PING_TIMEOUT),ip],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                               timeout=PING_TIMEOUT+1)
        return r.returncode == 0
    except:
        return False

def get_hostname(ip):
    try: return socket.gethostbyaddr(ip)[0]
    except: return ""

def get_mac(ip):
    try:
        if IS_WIN:
            r = subprocess.run(["arp","-a",ip], capture_output=True, text=True, timeout=3)
            for line in r.stdout.splitlines():
                if ip in line:
                    for p in line.split():
                        if "-" in p and len(p)==17: return p.upper()
        else:
            r = subprocess.run(["arp","-n",ip], capture_output=True, text=True, timeout=3)
            for line in r.stdout.splitlines():
                if ip in line:
                    for p in line.split():
                        if ":" in p and len(p)==17: return p.upper()
            try:
                with open("/proc/net/arp") as f:
                    for line in f.readlines()[1:]:
                        parts = line.split()
                        if len(parts) > 3 and parts[0] == ip:
                            return parts[3].upper()
            except:
                pass
    except:
        pass
    return ""

def scan_single(ip):
    if not ping(ip):
        return None
    return {"ip": ip, "hostname": get_hostname(ip), "mac": get_mac(ip)}

# ══════════════════════════════════════════════
#  FIREBASE
# ══════════════════════════════════════════════
def fb_patch(path, data):
    url  = f"{FIREBASE_URL.rstrip('/')}/{path}.json"
    body = json.dumps(data, default=str).encode("utf-8")
    req  = urllib.request.Request(url, data=body, method="PATCH",
                                   headers={"Content-Type":"application/json"})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status == 200
    except Exception as e:
        log.error(f"Firebase: {e}")
        return False

def ip_key(ip):
    return ip.replace(".", "_")

# ══════════════════════════════════════════════
#  PASO 1 — Pedir info del cliente
# ══════════════════════════════════════════════
def setup_client(cfg, force=False):
    global CLIENT_NAME, CLIENT_KEY

    saved_name = cfg.get("client_name", "")
    saved_key  = cfg.get("client_key",  "")

    # Si ya está guardado y no es force, cargar y listo
    if saved_name and saved_key and not force:
        CLIENT_NAME = saved_name
        CLIENT_KEY  = saved_key
        return cfg

    clr()
    banner()
    print(f"  {Y}━━ Paso 1 de 2 — Información del Cliente ━━{RST}\n")
    print(f"  {DIM}Esto identifica al cliente en tu dashboard de MB Electronics.{RST}\n")

    if saved_name and force:
        print(f"  {DIM}Cliente actual: {W}{saved_name}{RST}  {DIM}(clave: {saved_key}){RST}")
        change = input(f"  {B}→ ¿Cambiar nombre del cliente? (s/n): {RST}").strip().lower()
        if change != "s":
            CLIENT_NAME = saved_name
            CLIENT_KEY  = saved_key
            return cfg

    while True:
        name = input(f"  {B}→ Nombre del cliente (Ej: Optometry World Gurabo): {RST}").strip()
        if name:
            break
        print(f"  {R}  El nombre no puede estar vacío.{RST}")

    # Generar clave automáticamente
    auto_key = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")
    print(f"\n  {DIM}  Clave generada: {W}{auto_key}{RST}")
    custom = input(f"  {B}→ Clave personalizada (Enter para usar «{auto_key}»): {RST}").strip()
    key = re.sub(r"[^a-z0-9_]", "_", (custom or auto_key).lower()).strip("_") or "cliente"

    CLIENT_NAME = name
    CLIENT_KEY  = key
    cfg["client_name"] = name
    cfg["client_key"]  = key
    save_config(cfg)

    print(f"\n  {G}✓ Cliente guardado: {W}{name}{RST}  {DIM}(clave: {key}){RST}")
    time.sleep(1.2)
    return cfg

# ══════════════════════════════════════════════
#  PASO 2 — Discovery y selección de dispositivos
# ══════════════════════════════════════════════
def discover_network():
    my_ip  = local_ip()
    prefix = net_prefix(my_ip)
    ips    = [f"{prefix}.{i}" for i in range(1, 255)]

    print(f"\n  {Y}Escaneando red {W}{prefix}.0/24{RST} {Y}...{RST}")
    print(f"  {DIM}(Puede tomar 30-60 segundos){RST}\n")

    found = []
    done  = 0

    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as ex:
        futures = {ex.submit(scan_single, ip): ip for ip in ips}
        for f in as_completed(futures):
            done += 1
            pct = int(done / len(ips) * 44)
            bar = "█" * pct + "░" * (44 - pct)
            print(f"\r  [{bar}] {done}/{len(ips)}", end="", flush=True)
            try:
                result = f.result()
                if result:
                    found.append(result)
            except:
                pass

    print(f"\r  {'─'*50}")
    found.sort(key=lambda x: [int(p) for p in x["ip"].split(".")])
    return found, my_ip

def selection_menu(found, existing_ips):
    clr()
    banner()
    print(f"  {Y}━━ Paso 2 de 2 — Selecciona los dispositivos a monitorear ━━{RST}\n")
    print(f"  {DIM}{'#':<5}{'IP':<16}{'Hostname':<28}{'MAC':<20}{'Ya monitoreado'}{RST}")
    print(f"  {'─'*76}")

    for i, d in enumerate(found, 1):
        already = f"{G}  ✓{RST}" if d["ip"] in existing_ips else ""
        hn  = (d["hostname"] or "—")[:26]
        mac = (d["mac"] or "—")
        color = G if d["ip"] in existing_ips else W
        print(f"  {Y}{i:<5}{RST}{color}{d['ip']:<16}{RST}{hn:<28}{DIM}{mac:<20}{RST}{already}")

    print(f"\n  {'─'*76}")
    print(f"  {C}Escribe los números separados por comas.{RST}  {DIM}Ej: {W}1,3,4,7{RST}")
    if existing_ips:
        print(f"  {DIM}Los marcados con ✓ ya estaban en tu lista anterior.{RST}")
    print()

    while True:
        try:
            raw = input(f"  {B}→ Selección: {RST}").strip()
            if not raw:
                print(f"  {R}  Selecciona al menos un dispositivo.{RST}")
                continue
            nums = [int(x.strip()) for x in raw.split(",") if x.strip()]
            selected = []
            valid = True
            for n in nums:
                if n < 1 or n > len(found):
                    print(f"  {R}  Número inválido: {n}  (rango válido: 1-{len(found)}){RST}")
                    valid = False
                    break
                dev = found[n-1]
                if dev not in selected:
                    selected.append(dev)
            if valid and selected:
                return selected
        except (ValueError, KeyboardInterrupt):
            print(f"\n  {R}  Escribe números separados por comas.{RST}")

def name_devices(selected, existing_devices):
    """Pide nombre personalizado para cada dispositivo seleccionado."""
    existing_map = {d["ip"]: d for d in existing_devices}
    print(f"\n  {Y}Asigna un nombre a cada dispositivo:{RST}")
    print(f"  {DIM}(Presiona Enter para mantener el hostname o nombre actual){RST}\n")

    for d in selected:
        prev = existing_map.get(d["ip"], {})
        current = prev.get("name") or d.get("hostname") or ""
        hint = f" [{current}]" if current else ""
        name_in = input(f"  {B}Nombre para {d['ip']}{hint}: {RST}").strip()
        d["name"] = name_in if name_in else current

    return selected

def add_manual(devices):
    print(f"\n  {Y}Agregar dispositivo por IP manualmente:{RST}")
    print(f"  {DIM}(Útil si el dispositivo no respondió el ping){RST}\n")
    ip = input(f"  {B}→ IP (o Enter para cancelar): {RST}").strip()
    if not ip:
        return devices
    parts = ip.split(".")
    if len(parts) != 4 or not all(p.isdigit() and 0 <= int(p) <= 255 for p in parts):
        print(f"  {R}  IP inválida.{RST}")
        return devices
    if any(d["ip"] == ip for d in devices):
        print(f"  {Y}  Ya está en la lista.{RST}")
        return devices
    name = input(f"  {B}→ Nombre para este dispositivo: {RST}").strip()
    devices.append({"ip": ip, "hostname": name, "mac": get_mac(ip), "name": name})
    print(f"  {G}✓ Agregado: {ip}{RST}")
    return devices

def remove_device(devices):
    if not devices:
        print(f"  {Y}No hay dispositivos en la lista.{RST}")
        return devices
    print(f"\n  {Y}Selecciona el número a eliminar:{RST}\n")
    for i, d in enumerate(devices, 1):
        nm = d.get("name") or d.get("hostname") or "—"
        print(f"  {W}{i}{RST} — {d['ip']:<16} {nm}")
    raw = input(f"\n  {B}→ Número (o Enter para cancelar): {RST}").strip()
    if not raw:
        return devices
    try:
        n = int(raw)
        if 1 <= n <= len(devices):
            rem = devices.pop(n-1)
            print(f"  {G}✓ Eliminado: {rem['ip']}{RST}")
    except ValueError:
        print(f"  {R}  Número inválido.{RST}")
    return devices

# ══════════════════════════════════════════════
#  SETUP PRINCIPAL
# ══════════════════════════════════════════════
def run_setup(force=False):
    cfg = load_config()

    # ── Paso 1: cliente ──
    cfg = setup_client(cfg, force=force)

    existing = cfg.get("devices", [])
    existing_ips = [d["ip"] for d in existing]

    # Si ya hay dispositivos y no es force, saltar selección
    if existing and not force:
        return cfg

    clr()
    banner()

    # Si hay dispositivos existentes y es reconfiguración
    if existing:
        print(f"  {Y}Dispositivos monitoreados actualmente:{RST}\n")
        for d in existing:
            nm = d.get("name") or d.get("hostname") or "—"
            print(f"    {G}●{RST} {d['ip']:<16} {nm}")

        print(f"\n  {W}1{RST} — Re-escanear y editar lista completa")
        print(f"  {W}2{RST} — Agregar dispositivo manualmente")
        print(f"  {W}3{RST} — Eliminar un dispositivo")
        print(f"  {W}4{RST} — Continuar sin cambios\n")

        opt = input(f"  {B}→ Opción: {RST}").strip()

        if opt == "2":
            existing = add_manual(existing)
            cfg["devices"] = existing
            save_config(cfg)
            return cfg
        elif opt == "3":
            existing = remove_device(existing)
            cfg["devices"] = existing
            save_config(cfg)
            return cfg
        elif opt == "4":
            return cfg
        # opt == "1" → caer al scan

    # ── Paso 2: escanear y seleccionar ──
    found, my_ip = discover_network()

    if not found:
        print(f"\n  {R}No se encontraron dispositivos activos.{RST}")
        print(f"  {DIM}Verifica que estés conectado a la red.{RST}")
        input(f"\n  {DIM}Presiona Enter para salir...{RST}")
        sys.exit(1)

    print(f"\n  {G}Se encontraron {len(found)} dispositivos activos.{RST}")

    selected = selection_menu(found, existing_ips)
    selected = name_devices(selected, existing)

    extra = input(f"\n  {C}¿Agregar algún dispositivo manualmente? (s/n): {RST}").strip().lower()
    if extra == "s":
        selected = add_manual(selected)

    cfg["devices"] = selected
    save_config(cfg)

    on = len(selected)
    print(f"\n  {G}✓ Listo. Se monitorearán {W}{on}{G} dispositivo(s).{RST}")
    time.sleep(2)
    return cfg

# ══════════════════════════════════════════════
#  MONITOR LOOP
# ══════════════════════════════════════════════
prev_status = {}
uptime_cnt  = {}

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[logging.FileHandler(LOG_FILE, encoding="utf-8")]
)
log = logging.getLogger("mb")

def check_device(d):
    ip     = d["ip"]
    alive  = ping(ip)
    status = "online" if alive else "offline"
    prev   = prev_status.get(ip)

    if ip not in uptime_cnt:
        uptime_cnt[ip] = {"checks": 0, "online": 0}
    uptime_cnt[ip]["checks"] += 1
    if alive:
        uptime_cnt[ip]["online"] += 1

    c   = uptime_cnt[ip]
    pct = round(c["online"] / c["checks"] * 100, 1) if c["checks"] else 0
    now = datetime.now(timezone.utc).isoformat()

    payload = {
        "ip":         ip,
        "status":     status,
        "hostname":   d.get("name") or d.get("hostname") or "",
        "mac":        d.get("mac", ""),
        "os":         "",
        "last_seen":  now,
        "uptime_pct": pct,
        "client":     CLIENT_NAME,
    }

    if status == "offline" and prev == "online":
        payload["offline_since"] = now
        log.warning(f"OFFLINE: {ip} ({payload['hostname']})")
    elif status == "online" and prev == "offline":
        payload["offline_since"] = None
        log.info(f"ONLINE: {ip}")
    elif prev is None:
        log.info(f"Iniciando: {ip} -> {status}")

    prev_status[ip] = status
    fb_patch(f"agents/{CLIENT_KEY}/devices/{ip_key(ip)}", payload)
    return ip, status

def print_status(devices):
    clr()
    banner()
    now_str = datetime.now().strftime("%d/%m/%Y  %H:%M:%S")
    print(f"  {DIM}Última verificación: {now_str}{RST}\n")
    print(f"  {DIM}{'Nombre':<22}{'IP':<16}{'Estado':<12}{'Uptime'}{RST}")
    print(f"  {'─'*58}")

    for d in devices:
        ip  = d["ip"]
        nm  = (d.get("name") or d.get("hostname") or ip)[:20]
        st  = prev_status.get(ip, "—")
        c   = uptime_cnt.get(ip, {})
        pct = f"{round(c.get('online',0)/c.get('checks',1)*100)}%" if c.get("checks") else "—"

        if st == "online":
            chip = f"{G}● ONLINE  {RST}"
        elif st == "offline":
            chip = f"{R}● OFFLINE {RST}"
        else:
            chip = f"{Y}● —       {RST}"

        print(f"  {W}{nm:<22}{RST}{DIM}{ip:<16}{RST}{chip}  {DIM}{pct}{RST}")

    total = len(devices)
    on    = sum(1 for d in devices if prev_status.get(d["ip"]) == "online")
    off   = total - on

    print(f"\n  {'─'*58}")
    print(f"  {G}{on} online{RST}  {R}{off} offline{RST}  {DIM}de {total} dispositivos{RST}")
    print(f"\n  {DIM}Próximo scan en {SCAN_INTERVAL}s  |  Ctrl+C para opciones{RST}\n")

def run_monitor(cfg):
    devices = cfg.get("devices", [])
    if not devices:
        print(f"\n  {R}No hay dispositivos configurados. Corre el agente de nuevo.{RST}\n")
        return

    # Registrar agente en Firebase
    fb_patch(f"agents/{CLIENT_KEY}", {
        "client_name": CLIENT_NAME,
        "agent_ip":    local_ip(),
        "agent_host":  socket.gethostname(),
        "agent_os":    f"{platform.system()} {platform.release()}",
        "last_scan":   datetime.now(timezone.utc).isoformat(),
    })

    log.info(f"Monitoreando {len(devices)} dispositivos para {CLIENT_NAME}")

    while True:
        try:
            with ThreadPoolExecutor(max_workers=min(len(devices), 20)) as ex:
                futures = [ex.submit(check_device, d) for d in devices]
                for f in as_completed(futures):
                    try: f.result()
                    except Exception as e: log.error(f"Error: {e}")

            print_status(devices)

            fb_patch(f"agents/{CLIENT_KEY}", {
                "last_scan": datetime.now(timezone.utc).isoformat()
            })

            time.sleep(SCAN_INTERVAL)

        except KeyboardInterrupt:
            print(f"\n\n  {Y}Pausado. ¿Qué deseas hacer?{RST}\n")
            print(f"  {W}1{RST} — Continuar monitoreando")
            print(f"  {W}2{RST} — Editar dispositivos")
            print(f"  {W}3{RST} — Salir\n")
            opt = input(f"  {B}→ Opción: {RST}").strip()
            if opt == "2":
                cfg = run_setup(force=True)
                devices = cfg.get("devices", [])
            elif opt == "3":
                print(f"\n  {G}MB Electronics Agent detenido.{RST}\n")
                sys.exit(0)

# ══════════════════════════════════════════════
#  MAIN
# ══════════════════════════════════════════════
def main():
    force = "--config" in sys.argv or "-c" in sys.argv

    clr()
    banner()
    print(f"  {DIM}Verificando conexión a internet...{RST}", end="", flush=True)
    try:
        urllib.request.urlopen("https://www.google.com", timeout=5)
        print(f" {G}OK{RST}")
    except:
        print(f" {R}Sin internet{RST}")
        log.warning("Sin internet al inicio")
    time.sleep(0.5)

    cfg = run_setup(force=force)
    run_monitor(cfg)

if __name__ == "__main__":
    main()
