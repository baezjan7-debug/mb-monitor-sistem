#!/usr/bin/env python3
"""
MB Electronics — Network Monitor Agent v4
- Sin colores ANSI en Windows CMD (compatible con cualquier terminal)
- Detecta offline correctamente y actualiza Firebase al momento
- Primera vez: pide nombre del cliente y seleccion de dispositivos
Compatible Windows y Linux.
"""

import os, sys, re, json, socket, platform, subprocess, time, logging, urllib.request
import ssl
from datetime import datetime, timezone
from concurrent.futures import ThreadPoolExecutor, as_completed

# ── Fix SSL para Windows 7 y sistemas con certificados desactualizados ──
def create_ssl_context():
    ctx = ssl.create_default_context()
    # Si falla la verificacion de certificados (Windows 7), desactivarla
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    return ctx

# Parchar urllib para usar nuestro contexto SSL
_ssl_ctx = create_ssl_context()
_orig_urlopen = urllib.request.urlopen
def _safe_urlopen(url, *args, **kwargs):
    if "context" not in kwargs:
        kwargs["context"] = _ssl_ctx
    return _orig_urlopen(url, *args, **kwargs)
urllib.request.urlopen = _safe_urlopen

# ─────────────────────────────────────────────
FIREBASE_URL  = "https://mb-electronics-monitor-default-rtdb.firebaseio.com"
SCAN_INTERVAL = 30   # segundos entre cada verificacion
PING_TIMEOUT  = 2    # segundos de espera por ping
MAX_WORKERS   = 80
CONFIG_FILE   = "mb_devices.json"
LOG_FILE      = "mb_agent.log"
# ─────────────────────────────────────────────

CLIENT_NAME = ""
CLIENT_KEY  = ""
IS_WIN = platform.system() == "Windows"

# ── Detectar si la terminal soporta colores ANSI ──
def supports_ansi():
    if IS_WIN:
        # Windows Terminal y PowerShell moderno soportan ANSI
        # CMD clasico NO lo soporta bien
        term = os.environ.get("TERM_PROGRAM", "") or os.environ.get("WT_SESSION", "")
        if term:
            return True
        # Intentar activar modo ANSI en Windows 10+
        try:
            import ctypes
            kernel32 = ctypes.windll.kernel32
            kernel32.SetConsoleMode(kernel32.GetStdHandle(-11), 7)
            return True
        except:
            return False
    return True  # Linux/Mac siempre soportan

USE_COLOR = supports_ansi()

def c(code, text):
    """Aplica color solo si la terminal lo soporta."""
    if not USE_COLOR:
        return text
    codes = {
        "red":    "\033[91m", "green":  "\033[92m", "yellow": "\033[93m",
        "blue":   "\033[94m", "cyan":   "\033[96m", "white":  "\033[97m",
        "dim":    "\033[2m",  "bold":   "\033[1m",  "reset":  "\033[0m",
    }
    return codes.get(code, "") + str(text) + "\033[0m"

def clr():
    os.system("cls" if IS_WIN else "clear")

def banner():
    print("")
    print("  ================================================")
    print("      MB Electronics -- Network Agent v4")
    print("         Monitor de Red Local")
    print("  ================================================")
    if CLIENT_NAME:
        print(f"  Cliente : {CLIENT_NAME}  ({CLIENT_KEY})")
    print("")

def divider(char="─", width=52):
    print("  " + char * width)

# ══════════════════════════════════════════════
#  CONFIG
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
#  NETWORK
# ══════════════════════════════════════════════
def local_ip():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except:
        return "127.0.0.1"

def net_prefix(ip):
    return ".".join(ip.split(".")[:3])

def ping(ip):
    try:
        if IS_WIN:
            r = subprocess.run(
                ["ping", "-n", "1", "-w", str(PING_TIMEOUT * 1000), ip],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                timeout=PING_TIMEOUT + 2
            )
        else:
            r = subprocess.run(
                ["ping", "-c", "1", "-W", str(PING_TIMEOUT), ip],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                timeout=PING_TIMEOUT + 2
            )
        return r.returncode == 0
    except:
        return False

def get_hostname(ip):
    try:
        return socket.gethostbyaddr(ip)[0]
    except:
        return ""

def get_mac(ip):
    try:
        if IS_WIN:
            r = subprocess.run(["arp", "-a", ip], capture_output=True, text=True, timeout=3)
            for line in r.stdout.splitlines():
                if ip in line:
                    for p in line.split():
                        if "-" in p and len(p) == 17:
                            return p.upper()
        else:
            r = subprocess.run(["arp", "-n", ip], capture_output=True, text=True, timeout=3)
            for line in r.stdout.splitlines():
                if ip in line:
                    for p in line.split():
                        if ":" in p and len(p) == 17:
                            return p.upper()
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
    """Para el discovery inicial — solo reporta los que responden."""
    if not ping(ip):
        return None
    return {"ip": ip, "hostname": get_hostname(ip), "mac": get_mac(ip)}

# ══════════════════════════════════════════════
#  FIREBASE
# ══════════════════════════════════════════════
def fb_patch(path, data):
    url  = f"{FIREBASE_URL.rstrip('/')}/{path}.json"
    body = json.dumps(data, default=str).encode("utf-8")
    req  = urllib.request.Request(
        url, data=body, method="PATCH",
        headers={"Content-Type": "application/json"}
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status == 200
    except Exception as e:
        log.error(f"Firebase error: {e}")
        return False

def ip_key(ip):
    return ip.replace(".", "_")

# ══════════════════════════════════════════════
#  SETUP — Cliente
# ══════════════════════════════════════════════
def setup_client(cfg, force=False):
    global CLIENT_NAME, CLIENT_KEY

    saved_name = cfg.get("client_name", "")
    saved_key  = cfg.get("client_key", "")

    if saved_name and saved_key and not force:
        CLIENT_NAME = saved_name
        CLIENT_KEY  = saved_key
        return cfg

    clr()
    banner()
    print("  [ Paso 1 de 2 -- Informacion del Cliente ]")
    print("")
    print("  Esto identifica al cliente en tu dashboard.")
    print("")

    if saved_name and force:
        print(f"  Cliente actual: {saved_name}  (clave: {saved_key})")
        change = input("  Cambiar nombre del cliente? (s/n): ").strip().lower()
        if change != "s":
            CLIENT_NAME = saved_name
            CLIENT_KEY  = saved_key
            return cfg

    while True:
        name = input("  Nombre del cliente (Ej: Optometry World Gurabo): ").strip()
        if name:
            break
        print("  ERROR: El nombre no puede estar vacio.")

    auto_key = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")
    print(f"  Clave generada automaticamente: {auto_key}")
    custom = input(f"  Clave personalizada (Enter para usar [{auto_key}]): ").strip()
    key = re.sub(r"[^a-z0-9_]", "_", (custom or auto_key).lower()).strip("_") or "cliente"

    CLIENT_NAME = name
    CLIENT_KEY  = key
    cfg["client_name"] = name
    cfg["client_key"]  = key
    save_config(cfg)

    print("")
    print(f"  OK -- Cliente: {name}  |  Clave: {key}")
    time.sleep(1.2)
    return cfg

# ══════════════════════════════════════════════
#  SETUP — Discovery y seleccion
# ══════════════════════════════════════════════
def discover_network():
    my_ip  = local_ip()
    prefix = net_prefix(my_ip)
    ips    = [f"{prefix}.{i}" for i in range(1, 255)]

    print("")
    print(f"  Escaneando red {prefix}.0/24 ...")
    print("  (Puede tomar 30-60 segundos)")
    print("")

    found = []
    done  = 0

    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as ex:
        futures = {ex.submit(scan_single, ip): ip for ip in ips}
        for f in as_completed(futures):
            done += 1
            pct  = int(done / len(ips) * 40)
            bar  = "#" * pct + "." * (40 - pct)
            print(f"\r  [{bar}] {done}/{len(ips)}", end="", flush=True)
            try:
                result = f.result()
                if result:
                    found.append(result)
            except:
                pass

    print(f"\r  " + "─" * 50)
    found.sort(key=lambda x: [int(p) for p in x["ip"].split(".")])
    return found, my_ip

def selection_menu(found, existing_ips):
    clr()
    banner()
    print("  [ Paso 2 de 2 -- Selecciona los dispositivos a monitorear ]")
    print("")
    print(f"  {'#':<5}{'IP':<16}{'Hostname':<28}{'Monitoreado'}")
    divider()

    for i, d in enumerate(found, 1):
        already = " [YA EN LISTA]" if d["ip"] in existing_ips else ""
        hn      = (d["hostname"] or "---")[:26]
        print(f"  {i:<5}{d['ip']:<16}{hn:<28}{already}")

    divider()
    print("")
    print("  Escribe los numeros separados por comas.")
    print("  Ejemplo:  1,3,4,7")
    print("")

    while True:
        try:
            raw = input("  Seleccion: ").strip()
            if not raw:
                print("  Selecciona al menos un dispositivo.")
                continue
            nums     = [int(x.strip()) for x in raw.split(",") if x.strip()]
            selected = []
            valid    = True
            for n in nums:
                if n < 1 or n > len(found):
                    print(f"  Numero invalido: {n}  (rango: 1-{len(found)})")
                    valid = False
                    break
                dev = found[n - 1]
                if dev not in selected:
                    selected.append(dev)
            if valid and selected:
                return selected
        except (ValueError, KeyboardInterrupt):
            print("  Escribe numeros separados por comas.")

def name_devices(selected, existing_devices):
    existing_map = {d["ip"]: d for d in existing_devices}
    print("")
    print("  Asigna un nombre a cada dispositivo:")
    print("  (Presiona Enter para usar el hostname detectado)")
    print("")
    for d in selected:
        prev    = existing_map.get(d["ip"], {})
        current = prev.get("name") or d.get("hostname") or ""
        hint    = f" [{current}]" if current else ""
        name_in = input(f"  Nombre para {d['ip']}{hint}: ").strip()
        d["name"] = name_in if name_in else current
    return selected

def add_manual(devices):
    print("")
    print("  Agregar dispositivo por IP manualmente:")
    ip = input("  IP (o Enter para cancelar): ").strip()
    if not ip:
        return devices
    parts = ip.split(".")
    if len(parts) != 4 or not all(p.isdigit() and 0 <= int(p) <= 255 for p in parts):
        print("  IP invalida.")
        return devices
    if any(d["ip"] == ip for d in devices):
        print("  Ya esta en la lista.")
        return devices
    name = input("  Nombre para este dispositivo: ").strip()
    devices.append({"ip": ip, "hostname": name, "mac": get_mac(ip), "name": name})
    print(f"  OK -- Agregado: {ip}")
    return devices

def remove_device(devices):
    if not devices:
        print("  No hay dispositivos en la lista.")
        return devices
    print("")
    print("  Selecciona el numero a eliminar:")
    print("")
    for i, d in enumerate(devices, 1):
        nm = d.get("name") or d.get("hostname") or "---"
        print(f"  {i}  --  {d['ip']:<16}  {nm}")
    raw = input("\n  Numero (o Enter para cancelar): ").strip()
    if not raw:
        return devices
    try:
        n = int(raw)
        if 1 <= n <= len(devices):
            rem = devices.pop(n - 1)
            print(f"  OK -- Eliminado: {rem['ip']}")
    except ValueError:
        print("  Numero invalido.")
    return devices

def run_setup(force=False):
    cfg = load_config()
    cfg = setup_client(cfg, force=force)

    existing     = cfg.get("devices", [])
    existing_ips = [d["ip"] for d in existing]

    if existing and not force:
        return cfg

    clr()
    banner()

    if existing:
        print("  Dispositivos monitoreados actualmente:")
        print("")
        for d in existing:
            nm = d.get("name") or d.get("hostname") or "---"
            print(f"    + {d['ip']:<16}  {nm}")
        print("")
        print("  1 -- Re-escanear y editar lista")
        print("  2 -- Agregar dispositivo manualmente")
        print("  3 -- Eliminar un dispositivo")
        print("  4 -- Continuar sin cambios")
        print("")
        opt = input("  Opcion: ").strip()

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

    # Escanear red
    found, my_ip = discover_network()

    if not found:
        print("")
        print("  No se encontraron dispositivos activos.")
        print("  Verifica que estes conectado a la red.")
        input("\n  Presiona Enter para salir...")
        sys.exit(1)

    print(f"  Se encontraron {len(found)} dispositivos activos.")

    selected = selection_menu(found, existing_ips)
    selected = name_devices(selected, existing)

    extra = input("\n  Agregar algun dispositivo manualmente? (s/n): ").strip().lower()
    if extra == "s":
        selected = add_manual(selected)

    cfg["devices"] = selected
    save_config(cfg)

    print("")
    print(f"  OK -- Se monitorearan {len(selected)} dispositivo(s).")
    time.sleep(2)
    return cfg

# ══════════════════════════════════════════════
#  MONITOR — estado y Firebase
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
    """
    Verifica un dispositivo y SIEMPRE sube el estado a Firebase,
    tanto si esta online como offline.
    """
    ip     = d["ip"]
    alive  = ping(ip)
    status = "online" if alive else "offline"
    prev   = prev_status.get(ip)

    if ip not in uptime_cnt:
        uptime_cnt[ip] = {"checks": 0, "online": 0}
    uptime_cnt[ip]["checks"] += 1
    if alive:
        uptime_cnt[ip]["online"] += 1

    cc  = uptime_cnt[ip]
    pct = round(cc["online"] / cc["checks"] * 100, 1) if cc["checks"] else 0
    now = datetime.now(timezone.utc).isoformat()

    payload = {
        "ip":         ip,
        "status":     status,           # SIEMPRE se actualiza
        "hostname":   d.get("name") or d.get("hostname") or "",
        "mac":        d.get("mac", ""),
        "os":         "",
        "last_seen":  now,
        "uptime_pct": pct,
        "client":     CLIENT_NAME,
    }

    # Marcar cuando se fue offline
    if status == "offline" and prev != "offline":
        payload["offline_since"] = now
        log.warning(f"OFFLINE: {ip} ({payload['hostname']})")
    # Limpiar offline_since cuando vuelve
    elif status == "online" and prev == "offline":
        payload["offline_since"] = None
        log.info(f"ONLINE: {ip} ({payload['hostname']})")
    elif prev is None:
        log.info(f"Iniciando monitoreo: {ip} -> {status}")

    prev_status[ip] = status

    # Subir a Firebase — siempre, sin importar el estado
    ok = fb_patch(f"agents/{CLIENT_KEY}/devices/{ip_key(ip)}", payload)
    if not ok:
        log.error(f"No se pudo actualizar Firebase para {ip}")

    return ip, status

def print_status(devices):
    clr()
    banner()
    now_str = datetime.now().strftime("%d/%m/%Y  %H:%M:%S")
    print(f"  Ultima verificacion: {now_str}")
    print("")
    print(f"  {'Nombre':<22}{'IP':<16}{'Estado':<12}{'Uptime'}")
    divider()

    for d in devices:
        ip  = d["ip"]
        nm  = (d.get("name") or d.get("hostname") or ip)[:20]
        st  = prev_status.get(ip, "---")
        cc  = uptime_cnt.get(ip, {})
        pct = f"{round(cc.get('online',0) / cc.get('checks',1) * 100)}%" if cc.get("checks") else "---"

        if st == "online":
            status_str = "[ONLINE] "
        elif st == "offline":
            status_str = "[OFFLINE]"
        else:
            status_str = "[ --- ]  "

        print(f"  {nm:<22}{ip:<16}{status_str}   {pct}")

    divider()
    total = len(devices)
    on    = sum(1 for d in devices if prev_status.get(d["ip"]) == "online")
    off   = total - on
    print(f"  {on} online   {off} offline   de {total} dispositivos")
    print("")
    print(f"  Proximo scan en {SCAN_INTERVAL}s  |  Ctrl+C para opciones")
    print("")

def run_monitor(cfg):
    devices = cfg.get("devices", [])
    if not devices:
        print("")
        print("  No hay dispositivos configurados.")
        return

    # Registrar agente en Firebase
    fb_patch(f"agents/{CLIENT_KEY}", {
        "client_name": CLIENT_NAME,
        "agent_ip":    local_ip(),
        "agent_host":  socket.gethostname(),
        "agent_os":    f"{platform.system()} {platform.release()}",
        "last_scan":   datetime.now(timezone.utc).isoformat(),
    })

    log.info(f"Monitoreando {len(devices)} dispositivos para [{CLIENT_NAME}]")
    print("")
    print(f"  Iniciando monitoreo de {len(devices)} dispositivos...")
    print(f"  Actualizando Firebase cada {SCAN_INTERVAL} segundos.")
    time.sleep(1)

    while True:
        try:
            # Verificar TODOS los dispositivos en paralelo
            with ThreadPoolExecutor(max_workers=min(len(devices), 20)) as ex:
                futures = [ex.submit(check_device, d) for d in devices]
                for f in as_completed(futures):
                    try:
                        f.result()
                    except Exception as e:
                        log.error(f"Error verificando dispositivo: {e}")

            # Actualizar timestamp del agente
            fb_patch(f"agents/{CLIENT_KEY}", {
                "last_scan": datetime.now(timezone.utc).isoformat()
            })

            print_status(devices)
            time.sleep(SCAN_INTERVAL)

        except KeyboardInterrupt:
            print("")
            print("")
            print("  Pausado. Que deseas hacer?")
            print("")
            print("  1 -- Continuar monitoreando")
            print("  2 -- Editar dispositivos")
            print("  3 -- Salir")
            print("")
            opt = input("  Opcion: ").strip()
            if opt == "2":
                cfg     = run_setup(force=True)
                devices = cfg.get("devices", [])
                log.info(f"Lista actualizada: {len(devices)} dispositivos")
            elif opt == "3":
                print("")
                print("  MB Electronics Agent detenido.")
                print("")
                sys.exit(0)

# ══════════════════════════════════════════════
#  MAIN
# ══════════════════════════════════════════════
def main():
    force = "--config" in sys.argv or "-c" in sys.argv

    clr()
    banner()
    print("  Verificando conexion a internet...", end="", flush=True)
    try:
        urllib.request.urlopen("https://www.google.com", timeout=5)
        print(" OK")
    except:
        print(" Sin internet")
        log.warning("Sin internet al inicio")
    time.sleep(0.5)

    cfg = run_setup(force=force)
    run_monitor(cfg)

if __name__ == "__main__":
    main()
