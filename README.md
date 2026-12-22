# Mídia no MiniPC

O Compose em `/Projects/media` roda Autobrr, Bazarr, Jellyfin, Prowlarr, qBittorrent, Radarr, Seerr, Sonarr e o conector `media-cloudflared`. O AdGuard e o Caddy atendem os mesmos domínios pela LAN. O Autobrr é atendido pela LAN; fora da LAN, o túnel remoto `media` publica as outras sete aplicações.

| Aplicação | Endereço | Origem no túnel | Acesso externo |
| --- | --- | --- | --- |
| Autobrr | <https://autobrr.home.joaogabriel.org/> | HTTPS local via Caddy | LAN e login do Autobrr |
| Bazarr | <https://bazarr.joaogabriel.org/login> | `http://bazarr:6767` | Cloudflare Access e login do Bazarr |
| Jellyfin | <https://jellyfin.joaogabriel.org/> | `http://jellyfin-origin:8096` | Cloudflare Access e login do Jellyfin |
| Prowlarr | <https://prowlarr.joaogabriel.org/> | `http://prowlarr:9696` | Cloudflare Access |
| qBittorrent | <https://qbittorrent.joaogabriel.org/> | `http://qbittorrent:8082` | Login do qBittorrent |
| Radarr | <https://radarr.joaogabriel.org/> | `http://radarr:7878` | Cloudflare Access |
| Seerr | <https://seerr.joaogabriel.org/> | `http://seerr:5055` | Login do Seerr |
| Sonarr | <https://sonarr.joaogabriel.org/> | `http://sonarr:8989` | Cloudflare Access |

Os sete CNAMEs com proxy apontam para o mesmo `<tunnel-id>.cfargotunnel.com`. No túnel, cadastre as sete origens e termine a lista de regras com `http_status:404`. O Caddy e as regras DNS da LAN ficam em [rede-doméstica](https://github.com/jgcl/claude_code/tree/main/deploy/rede-domestica).

## Operação

Rode os comandos em `/Projects/media` no MiniPC. Em uma instalação nova, crie as redes externas e os diretórios como o usuário de serviço (UID e GID 1000).

```sh
docker network inspect media-automation >/dev/null 2>&1 || docker network create media-automation
docker network inspect jellyfin-proxy >/dev/null 2>&1 || docker network create jellyfin-proxy
mkdir -p {autobrr,bazarr,jellyfin,prowlarr,qbittorrent,radarr,seerr,sonarr}/config jellyfin/cache data/{downloads,filmes,series}
docker compose up -d --wait autobrr bazarr jellyfin prowlarr qbittorrent radarr seerr sonarr
```

Configure a autenticação dos aplicativos e as regras do Cloudflare Access antes de publicar os domínios. No Jellyfin, mantenha a sub-rede de `jellyfin-proxy` em **Proxies conhecidos**. Guarde o token de execução do túnel em `.cloudflared-token`, na raiz do projeto, com permissão `0600`.

```sh
docker compose up -d --wait
docker compose ps
```

## Autobrr

O Autobrr usa a rede `media-automation` e abre em <https://autobrr.home.joaogabriel.org/> pela LAN. A configuração e as credenciais ficam em `autobrr/config/`, fora do Git. A categoria `autobrr` no qBittorrent salva os arquivos em `/media/downloads/autobrr`.

O filtro de TorrentLeech aceita FreeLeech, com tamanho máximo de 30 GB e sem limite de quantidade total. O filtro externo executa `/usr/local/bin/autobrr-space` com o argumento `{{.Size}}` (tamanho do release em bytes) e exige espaço suficiente para esse download e uma reserva de 300 GB livres para os downloads dos demais aplicativos. A checagem usa a mesma partição dos downloads e a proteção de disco do qBittorrent continua ativa. Os torrents ficam disponíveis para seed.

Valide a checagem antes de ativar o filtro:

```sh
docker compose exec autobrr /usr/local/bin/autobrr-space 30000000000
```

## Porta de seed do qBittorrent

O Compose configura a porta fixa `51413` por meio de `TORRENTING_PORT` e publica TCP/UDP em `192.168.31.147`. A Vivo encaminha a porta do IP público para a WAN do Redmi, que encaminha para o MiniPC. O Redmi mantém a concessão sem prazo e a Vivo concede 24 horas.

O script `ops/seed_port.py` consulta os dois roteadores e restaura encaminhamentos ausentes. O cron do usuário `gabriel` verifica a cada 15 minutos e após o boot. Às 00h07 e 12h07, o script recria as regras da Vivo para renovar a concessão, pois o firmware recusa a renovação de uma regra existente.

Para conferir ou renovar manualmente:

```sh
python3 -B /Projects/media/ops/seed_port.py
python3 -B /Projects/media/ops/seed_port.py --renew
crontab -l
journalctl -t media-seed-port -n 20 --no-pager
```

O script usa a WAN ativa da Vivo. A Goin precisa de encaminhamento próprio quando usada como operadora principal.

## Proteção de disco do qBittorrent

O timer `media-disk-guard.timer` inicia com o MiniPC e verifica a partição de `data/downloads` a cada segundo após a última execução. No MiniPC, a proteção usa os limites absolutos definidos em `/etc/media-disk-guard/settings`: ao chegar a **150 MB livres** ou menos, o script pausa pela API os torrents incompletos que estão rodando ou na fila, inclusive os que entrarem depois. Torrents completos continuam em seed.

A proteção continua até haver **mais de 1 GB livre**. O script registra as próprias pausas em `/var/lib/media-disk-guard/paused.json` para retomá-las depois, inclusive após reiniciar o MiniPC. Pausas anteriores à proteção ficam como estavam. O script não apaga arquivos. O uso ainda pode subir entre checagens ou por gravações de outros serviços.

### Instalar no MiniPC

Rode em `/Projects/media`, com o qBittorrent já configurado. As unidades usam o endereço direto do qBittorrent na LAN. A credencial fica criptografada com a chave deste MiniPC e fora do Git. Repita o comando de criptografia se mudar o login do qBittorrent.

```sh
sudo install -d -m 0700 /etc/media-disk-guard
sudo -v
python3 -c 'import getpass, json; print(json.dumps({"username": getpass.getpass("Usuário qBittorrent: "), "password": getpass.getpass("Senha qBittorrent: ")}))' | \
  sudo -n systemd-creds encrypt --with-key=host --name=qbittorrent.json - /etc/media-disk-guard/qbittorrent.cred.new
sudo mv /etc/media-disk-guard/qbittorrent.cred.new /etc/media-disk-guard/qbittorrent.cred
sudo install -D -m 0644 ops/disk_guard.py /usr/local/libexec/media-disk-guard.py
sudo install -m 0644 ops/media-disk-guard.{service,timer} /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now media-disk-guard.timer
```

### Configurar e verificar

Para sobrescrever os padrões, crie `/etc/media-disk-guard/settings` com os valores desejados. Use um caminho no MiniPC para `DISK_PATH`. Os limites absolutos são expressos em GB decimais e aceitam valores fracionários (0.15 GB = 150 MB) e `RESUME_FREE_GB` deve superar `PAUSE_FREE_GB`. Se ambos estiverem ausentes, os limites percentuais `PAUSE_AT` e `RESUME_BELOW` continuam disponíveis. O arquivo é lido a cada execução.

```ini
DISK_PATH=/Projects/media/data/downloads
QBITTORRENT_URL=http://192.168.31.147:8082
PAUSE_FREE_GB=0.15
RESUME_FREE_GB=1
```

Para mudar o intervalo, edite o timer com `sudo systemctl edit media-disk-guard.timer`. Na seção `[Timer]`, inclua `OnUnitInactiveSec=` vazio para limpar a agenda anterior e depois `OnBootSec=20s` e o novo `OnUnitInactiveSec=`. Aplique com `sudo systemctl restart media-disk-guard.timer`.

```sh
systemctl list-timers media-disk-guard.timer
journalctl -u media-disk-guard.service -n 30 --no-pager
python3 -B -m unittest discover -s ops
sudo systemctl disable --now media-disk-guard.timer  # desativar
```

Desativar o timer deixa os downloads pausados. Para retomar manualmente pela interface, espere o disco ter espaço disponível.


## Legendas

O Bazarr usa `sonarr:8989` e `radarr:7878` na rede `media-automation`. As bibliotecas são montadas nos mesmos caminhos dos aplicativos, `/media/series` e `/media/filmes`. Assim, o Bazarr salva as legendas em UTF-8 ao lado do vídeo para reprodução no Jellyfin.

O perfil **Português (Brasil)** é o padrão para filmes e séries. Ele busca legendas completas em PT-BR, considera faixas de texto já embutidas e pode ajustar o sincronismo pelo áudio. Use o usuário `gabriel` no Bazarr. Fora da LAN, o Cloudflare Access aplica a mesma política do Sonarr antes do login do Bazarr. A configuração e as chaves das integrações ficam em `bazarr/config/`, que é ignorado pelo Git.

## Dados

Cada aplicativo guarda o banco e as configurações em sua própria pasta `config/`. Pare o serviço antes de copiar o diretório para backup. O Jellyfin mantém seu cache em `jellyfin/cache/` e disponibiliza o plugin Litefin em <https://jellyfin.joaogabriel.org/litefin/> quando instalado.

A pasta `data/` reúne `downloads/`, `filmes/` e `series/`. Sonarr e Radarr montam essa pasta em `/media` para fazer hardlinks dos downloads para as bibliotecas. O qBittorrent grava em `/media/downloads` e o Jellyfin acessa `/media` em modo somente leitura. No MiniPC, os caminhos anteriores em `/Projects/media` são links para essas pastas. As integrações usam os nomes Docker dos serviços na rede `media-automation`.
