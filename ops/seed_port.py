#!/usr/bin/env python3
"""Renew qBittorrent's UPnP mappings across the Redmi and Vivo routers."""

import argparse
import ipaddress
import socket
import xml.etree.ElementTree as ET
from urllib.error import HTTPError
from urllib.parse import urljoin, urlsplit
from urllib.request import Request, urlopen
from xml.sax.saxutils import escape

PORT = 51413
DESCRIPTION = "qBittorrent MiniPC"


def discover(router):
    request = (
        f"M-SEARCH * HTTP/1.1\r\nHOST: {router}:1900\r\n"
        'MAN: "ssdp:discover"\r\nMX: 1\r\n'
        "ST: urn:schemas-upnp-org:device:InternetGatewayDevice:1\r\n\r\n"
    )
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.settimeout(5)
        sock.sendto(request.encode(), (router, 1900))
        data, sender = sock.recvfrom(8192)
    headers = dict(line.split(":", 1) for line in data.decode().splitlines() if ":" in line)
    location = next(value.strip() for key, value in headers.items() if key.lower() == "location")
    if sender[0] != router or urlsplit(location).hostname != router:
        raise RuntimeError(f"Resposta SSDP inesperada de {router}")
    with urlopen(location, timeout=5) as response:
        root = ET.fromstring(response.read())
    for service in root.findall(".//{*}service"):
        kind = service.findtext("{*}serviceType", "")
        if "WANIPConnection" in kind or "WANPPPConnection" in kind:
            control = urljoin(location, service.findtext("{*}controlURL"))
            if urlsplit(control).hostname == router:
                return control, kind
    raise RuntimeError(f"Serviço UPnP IGD ausente em {router}")


def soap(gateway, action, **arguments):
    control, kind = gateway
    fields = "".join(f"<{key}>{escape(str(value))}</{key}>" for key, value in arguments.items())
    body = (
        '<s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/" '
        's:encodingStyle="http://schemas.xmlsoap.org/soap/encoding/">'
        f'<s:Body><u:{action} xmlns:u="{kind}">{fields}</u:{action}></s:Body></s:Envelope>'
    )
    request = Request(
        control, data=body.encode(),
        headers={"Content-Type": 'text/xml; charset="utf-8"', "SOAPAction": f'"{kind}#{action}"'},
    )
    try:
        with urlopen(request, timeout=5) as response:
            root = ET.fromstring(response.read())
    except HTTPError as error:
        root = ET.fromstring(error.read())
        if root.findtext(".//{*}errorCode") == "713":
            return None
        raise RuntimeError(f"{control} {action}: {root.findtext('.//{*}errorDescription')}") from error
    result = root.find(f".//{{*}}{action}Response")
    return {child.tag.split("}")[-1]: child.text for child in result}


def mappings(gateway):
    # The Vivo firmware returns port 0 in GetSpecificPortMappingEntry.
    result = {}
    for index in range(1024):
        entry = soap(gateway, "GetGenericPortMappingEntry", NewPortMappingIndex=index)
        if entry is None:
            return result
        if entry["NewExternalPort"] == str(PORT) and entry["NewRemoteHost"] in (None, "", "0.0.0.0"):
            result[entry["NewProtocol"]] = entry
    raise RuntimeError("Lista de encaminhamentos UPnP excedeu 1024 entradas")


def renew(gateway, client, lease, refresh=False):
    existing = mappings(gateway)
    for protocol in ("TCP", "UDP"):
        entry = existing.get(protocol)
        if entry:
            correct = (
                entry["NewInternalClient"] == client
                and entry["NewInternalPort"] == str(PORT)
                and entry["NewEnabled"] == "1"
            )
            if correct and (not refresh or entry["NewPortMappingDescription"] != DESCRIPTION):
                continue
            if entry["NewPortMappingDescription"] != DESCRIPTION:
                raise RuntimeError(f"Porta {PORT}/{protocol} já encaminhada para outro serviço")
            # Vivo rejects AddPortMapping for an existing entry, even with identical arguments.
            soap(gateway, "DeletePortMapping", NewRemoteHost="",
                 NewExternalPort=PORT, NewProtocol=protocol)
        soap(gateway, "AddPortMapping", NewRemoteHost="", NewExternalPort=PORT,
             NewProtocol=protocol, NewInternalPort=PORT, NewInternalClient=client,
             NewEnabled=1, NewPortMappingDescription=DESCRIPTION, NewLeaseDuration=lease)
    verified = mappings(gateway)
    for protocol in ("TCP", "UDP"):
        entry = verified.get(protocol, {})
        if (entry.get("NewInternalClient"), entry.get("NewInternalPort"), entry.get("NewEnabled")) != (
            client, str(PORT), "1"
        ):
            raise RuntimeError(f"Falha ao verificar {PORT}/{protocol} para {client}")
    print(f"TCP/UDP {PORT} encaminhados para {client}", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--renew", action="store_true", help="Renova a concessão de 24 horas da Vivo")
    args = parser.parse_args()
    redmi = discover("192.168.31.1")
    redmi_wan = ipaddress.ip_address(soap(redmi, "GetExternalIPAddress")["NewExternalIPAddress"])
    if redmi_wan not in ipaddress.ip_network("192.168.15.0/24"):
        raise RuntimeError("A WAN ativa do Redmi não está na rede da Vivo")
    renew(redmi, "192.168.31.147", 0)
    renew(discover("192.168.15.1"), str(redmi_wan), 86400, refresh=args.renew)


if __name__ == "__main__":
    main()
