"""Teste portmap.py contre un FAUX routeur UPnP local (serveur HTTP) : découverte de la description,
lecture de l'IP publique, AddPortMapping / DeletePortMapping. (Pas un vrai routeur : à valider chez soi.)"""
import http.server, os, sys, threading
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import portmap

calls = []
DESC = """<?xml version="1.0"?><root xmlns="urn:schemas-upnp-org:device-1-0"><device><deviceList><device><deviceList><device>
<serviceList><service><serviceType>urn:schemas-upnp-org:service:WANIPConnection:1</serviceType>
<controlURL>/ctl/IPConn</controlURL></service></serviceList></device></deviceList></device></deviceList></device></root>"""
class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        self.send_response(200); self.end_headers(); self.wfile.write(DESC.encode())
    def do_POST(self):
        body = self.rfile.read(int(self.headers["Content-Length"])).decode()
        action = self.headers["SOAPAction"].strip('"').split("#")[1]; calls.append((action, body))
        out = "<NewExternalIPAddress>203.0.113.7</NewExternalIPAddress>" if action == "GetExternalIPAddress" else ""
        self.send_response(200); self.end_headers(); self.wfile.write(f"<r>{out}</r>".encode())
srv = http.server.HTTPServer(("127.0.0.1", 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start()
igd = portmap.discover(location=f"http://127.0.0.1:{srv.server_port}/rootDesc.xml", local_ip="192.168.1.20")
ok = []
def check(n, c): ok.append(c); print(("PASS " if c else "FAIL ") + n, flush=True)
check("description UPnP lue, service WANIPConnection trouvé", igd is not None and igd.control_url.endswith("/ctl/IPConn"))
check("adresse publique lue (GetExternalIPAddress)", igd.external_ip() == "203.0.113.7")
check("redirection ajoutée (AddPortMapping TCP, bon client interne)", igd.add_mapping(47800, 47800) and any(a == "AddPortMapping" and "<NewInternalClient>192.168.1.20<" in b and "<NewProtocol>TCP<" in b for a, b in calls))
igd.delete_mapping(47800); check("redirection supprimée à la fermeture", calls[-1][0] == "DeletePortMapping")
check("CGNAT détecté", "carrier" in portmap.address_problem("100.64.3.2") and "private" not in portmap.address_problem("8.8.8.8") and portmap.address_problem("192.168.0.9") != "")
check("aucune box -> None (pas d'erreur)", portmap.discover(location="http://127.0.0.1:9/none.xml") is None)
print(f"{sum(ok)}/{len(ok)}"); sys.exit(0 if all(ok) else 1)
