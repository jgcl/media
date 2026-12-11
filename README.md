# Mídia no MiniPC

O Compose em `/Projects/media` roda Jellyfin, Prowlarr, qBittorrent, Radarr, Seerr, Sonarr e o conector `media-cloudflared`. O AdGuard e o Caddy atendem os mesmos domínios pela LAN. Fora da LAN, o túnel remoto `media` publica as seis aplicações.

| Aplicação | Endereço | Origem no túnel | Acesso externo |
| --- | --- | --- | --- |
| Jellyfin | <https://jellyfin.joaogabriel.org/> | `http://jellyfin-origin:8096` | Cloudflare Access e login do Jellyfin |
| Prowlarr | <https://prowlarr.joaogabriel.org/> | `http://prowlarr:9696` | Cloudflare Access |
| qBittorrent | <https://qbittorrent.joaogabriel.org/> | `http://qbittorrent:8082` | Cloudflare Access |
| Radarr | <https://radarr.joaogabriel.org/> | `http://radarr:7878` | Cloudflare Access |
| Seerr | <https://seerr.joaogabriel.org/> | `http://seerr:5055` | Cloudflare Access |
| Sonarr | <https://sonarr.joaogabriel.org/> | `http://sonarr:8989` | Cloudflare Access |

Os seis CNAMEs com proxy apontam para o mesmo `<tunnel-id>.cfargotunnel.com`. No túnel, cadastre as seis origens e termine a lista de regras com `http_status:404`. O Caddy e as regras DNS da LAN ficam em [rede-doméstica](https://github.com/jgcl/claude_code/tree/main/deploy/rede-domestica).

## Operação

Rode os comandos em `/Projects/media` no MiniPC. Em uma instalação nova, crie as redes externas e os diretórios como o usuário de serviço (UID e GID 1000).

```sh
docker network inspect media-automation >/dev/null 2>&1 || docker network create media-automation
docker network inspect jellyfin-proxy >/dev/null 2>&1 || docker network create jellyfin-proxy
mkdir -p {jellyfin,prowlarr,qbittorrent,radarr,seerr,sonarr}/config jellyfin/cache data/{downloads,filmes,series}
docker compose up -d --wait jellyfin prowlarr qbittorrent radarr seerr sonarr
```

Configure a autenticação dos aplicativos e as regras do Cloudflare Access antes de publicar os domínios. No Jellyfin, mantenha a sub-rede de `jellyfin-proxy` em **Proxies conhecidos**. Guarde o token de execução do túnel em `.cloudflared-token`, na raiz do projeto, com permissão `0600`.

```sh
docker compose up -d --wait
docker compose ps
```

## Dados

Cada aplicativo guarda o banco e as configurações em sua própria pasta `config/`. Pare o serviço antes de copiar o diretório para backup. O Jellyfin mantém seu cache em `jellyfin/cache/` e disponibiliza o plugin Litefin em <https://jellyfin.joaogabriel.org/litefin/> quando instalado.

A pasta `data/` reúne `downloads/`, `filmes/` e `series/`. Sonarr e Radarr montam essa pasta em `/media` para fazer hardlinks dos downloads para as bibliotecas. O qBittorrent grava em `/media/downloads` e o Jellyfin acessa `/media` em modo somente leitura. No MiniPC, os caminhos anteriores em `/Projects/media` são links para essas pastas. As integrações usam os nomes Docker dos serviços na rede `media-automation`.
