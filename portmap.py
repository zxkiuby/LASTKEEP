"""portmap.py - Ouverture automatique du port du routeur (UPnP / IGD) : « ça fait tout pour toi ».

L'hôte n'a plus à configurer son routeur : au moment de créer un lobby, le jeu cherche la box
Internet (SSDP), lui demande de rediriger le port TCP du lobby vers ce PC (AddPortMapping), lit
l'adresse publique (GetExternalIPAddress) et la transforme en code « Internet ». À la fermeture
du lobby, la redirection est supprimée.

Aucune dépendance (stdlib). Limites honnêtes : UPnP doit être activé sur la box (c'est le cas par
défaut sur la plupart) ; derrière un CGNAT (adresse partagée par l'opérateur) aucune redirection
n'est possible : il faut alors un serveur-relais (relayserver.py).
"""
from __future__ import annotations

import ipaddress
import re
import socket
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import dataclass

SSDP = ("239.255.255.250", 1900)
TARGETS = ("urn:schemas-upnp-org:device:InternetGatewayDevice:1",
           "urn:schemas-upnp-org:device:InternetGatewayDevice:2")
WAN_SERVICES = ("WANIPConnection", "WANPPPConnection")
HTTP_TIMEOUT = 3.0


@dataclass
class IGD:
    control_url: str
    service_type: str
    local_ip: str

    def _soap(self, action: str, args: dict[str, str]) -> str:
        body = "".join(f"<{k}>{v}</{k}>" for k, v in args.items())
        env = ('<?xml version="1.0"?><s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/" '
               's:encodingStyle="http://schemas.xmlsoap.org/soap/encoding/"><s:Body>'
               f'<u:{action} xmlns:u="{self.service_type}">{body}</u:{action}></s:Body></s:Envelope>')
        req = urllib.request.Request(self.control_url, data=env.encode("utf-8"), method="POST", headers={
            "Content-Type": 'text/xml; charset="utf-8"', "SOAPAction": f'"{self.service_type}#{action}"'})
        with urllib.request.urlopen(req, timeout=HTTP_TIMEOUT) as resp:
            return resp.read().decode("utf-8", "replace")

    def external_ip(self) -> str | None:
        try:
            m = re.search(r"<NewExternalIPAddress>([^<]*)</NewExternalIPAddress>",
                          self._soap("GetExternalIPAddress", {}))
            return m.group(1).strip() if m and m.group(1).strip() else None
        except OSError:
            return None

    def add_mapping(self, external_port: int, internal_port: int, description: str = "LASTKEEP",
                    lease: int = 0) -> bool:
        try:
            self._soap("AddPortMapping", {
                "NewRemoteHost": "", "NewExternalPort": str(external_port), "NewProtocol": "TCP",
                "NewInternalPort": str(internal_port), "NewInternalClient": self.local_ip,
                "NewEnabled": "1", "NewPortMappingDescription": description,
                "NewLeaseDuration": str(lease)})
            return True
        except OSError:
            return False

    def delete_mapping(self, external_port: int) -> None:
        try:
            self._soap("DeletePortMapping", {"NewRemoteHost": "", "NewExternalPort": str(external_port),
                                             "NewProtocol": "TCP"})
        except OSError:
            pass


def _from_description(xml_text: str, location: str, local_ip: str) -> IGD | None:
    """Trouve le service WAN*Connection dans la description UPnP de la box."""
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return None
    base = location
    for el in root.iter():
        if el.tag.endswith("URLBase") and (el.text or "").strip():
            base = el.text.strip()
    for svc in (e for e in root.iter() if e.tag.endswith("}service") or e.tag == "service"):
        fields = {c.tag.split("}")[-1]: (c.text or "").strip() for c in svc}
        stype = fields.get("serviceType", "")
        if any(w in stype for w in WAN_SERVICES) and fields.get("controlURL"):
            return IGD(urllib.parse.urljoin(base, fields["controlURL"]), stype, local_ip)
    return None


def discover(timeout: float = 2.5, location: str | None = None,
             local_ip: str = "") -> IGD | None:
    """Cherche la box. `location` (URL de description) court-circuite SSDP (tests)."""
    from netcore import local_ip as _lip
    local_ip = local_ip or _lip()
    locations: list[str] = [location] if location else []
    if not locations:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
        try:
            s.settimeout(0.6)
            s.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 2)
            for st in TARGETS:
                msg = ("M-SEARCH * HTTP/1.1\r\nHOST: 239.255.255.250:1900\r\nMAN: \"ssdp:discover\"\r\n"
                       f"MX: 2\r\nST: {st}\r\n\r\n").encode()
                try:
                    s.sendto(msg, SSDP)
                except OSError:
                    continue
            import time
            end = time.monotonic() + timeout
            while time.monotonic() < end:
                try:
                    data, _ = s.recvfrom(4096)
                except socket.timeout:
                    continue
                except OSError:
                    break
                m = re.search(rb"(?im)^location:\s*(\S+)", data)
                if m and m.group(1).decode() not in locations:
                    locations.append(m.group(1).decode())
        finally:
            s.close()
    for loc in locations:
        try:
            with urllib.request.urlopen(loc, timeout=HTTP_TIMEOUT) as resp:
                igd = _from_description(resp.read().decode("utf-8", "replace"), loc, local_ip)
        except (OSError, ValueError):
            continue
        if igd is not None:
            return igd
    return None


def address_problem(ip: str) -> str:
    """Pourquoi cette adresse « publique » ne permettra pas à des amis de se connecter (sinon '')."""
    try:
        a = ipaddress.ip_address(ip)
    except ValueError:
        return "unknown address"
    if a in ipaddress.ip_network("100.64.0.0/10"):
        return "carrier-grade NAT (your ISP shares one address between customers)"
    if a.is_private or a.is_loopback:
        return "not a public address (another router sits in front of yours)"
    return ""


def public_ip_lookup(timeout: float = 3.0) -> str | None:
    """Dernier recours : service gratuit de lecture de l'IP publique (une requête HTTPS)."""
    try:
        with urllib.request.urlopen("https://api.ipify.org", timeout=timeout) as resp:
            ip = resp.read().decode().strip()
        ipaddress.ip_address(ip)
        return ip
    except (OSError, ValueError):
        return None
