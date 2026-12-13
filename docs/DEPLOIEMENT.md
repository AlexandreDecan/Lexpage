# Déploiement de Lexpage (image Docker sur GHCR)

Le déploiement publie l'image `prod` du `Dockerfile` sur `ghcr.io/alexandredecan/lexpage`, puis la fait tourner sur
le serveur avec `deploy/compose.prod.yaml` (via SSH). Les assets frontend, `collectstatic` et
`DJANGO_SETTINGS_MODULE=settings_production` sont intégrés à l'image : le serveur n'a besoin ni de Node ni de Python.

> Tous les noms d'hôte, chemins et valeurs ci-dessous sont des **placeholders**. Les vraies valeurs vont dans les
> secrets GitHub et dans le fichier d'environnement du serveur, jamais dans le dépôt.

## Vue d'ensemble

1. Un tag `v*` est poussé (ou `deploy.yml` est lancé à la main via *Run workflow*).
2. Le job `verify-ci` vérifie qu'une exécution réussie de `ci.yml` existe pour ce commit.
3. Le job `publish` construit la cible `prod` et publie `vX.Y.Z`, `sha-<court>` et `latest` (tag `v*` uniquement).
4. Le job `deploy` (environment `production`, **approbation manuelle**) se connecte en SSH et exécute
   `deploy/deploy.sh` : sauvegarde `pg_dump`, `docker compose pull`, `migrate`, `up -d`, smoke test, retour
   arrière automatique si le smoke test échoue.

Un seul déploiement à la fois (`concurrency: deploy-production`, sans annulation).

## Prérequis serveur

- Docker Engine avec le plugin `docker compose`, `curl` et le client PostgreSQL (`pg_dump`, version >= celle du serveur).
- Un utilisateur dédié (`DEPLOY_USER`) membre du groupe `docker`, avec une clé SSH publique autorisée.
- Un répertoire de déploiement (`DEPLOY_PATH`, par exemple `/srv/lexpage`) contenant, hors du dépôt Git :
  - `lexpage.env` : variables d'environnement (voir ci-dessous), droits `600` ;
  - `.env` (facultatif) : `LEXPAGE_PORT`, `LEXPAGE_STATIC_DIR`, `LEXPAGE_MEDIA_DIR`, `LEXPAGE_BACKUP_DIR`.
  Le workflow y copie `compose.prod.yaml` et `deploy.sh` à chaque déploiement.
- Les répertoires des statiques et des médias doivent être inscriptibles par l'UID `10001` (utilisateur `appuser`
  de l'image) :
  ```sh
  install -d -o 10001 -g 10001 /srv/lexpage/static_pub /srv/lexpage/media_pub
  ```
- Une base PostgreSQL (version 17 recommandée) hébergée hors de ce compose. Redis 7 est fourni par le compose.
- Un reverse proxy qui termine HTTPS (voir plus bas).
- Si le paquet GHCR est privé : `docker login ghcr.io` sur le serveur avec un jeton en lecture seule (`read:packages`).

## Variables d'environnement (`lexpage.env`)

Lues par `app/settings_production.py` (aucune valeur n'est versionnée) :

| Variable | Obligatoire | Description |
| --- | --- | --- |
| `DJANGO_SECRET_KEY` | oui | Clé secrète Django (longue et aléatoire). |
| `DJANGO_ALLOWED_HOSTS` | oui | Noms d'hôte séparés par des virgules (le premier sert aussi de `SITE_DOMAIN`). |
| `DJANGO_CSRF_TRUSTED_ORIGINS` | oui | Origines avec schéma, par exemple `https://www.example.org`. |
| `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_HOST`, `POSTGRES_PORT` | oui en pratique | Connexion PostgreSQL. |
| `REDIS_LOCATION` | non | `hôte:port` de Redis (`redis:6379` avec ce compose). |
| `DJANGO_CONN_MAX_AGE` | non | Durée de vie des connexions en secondes (défaut 60). `CONN_HEALTH_CHECKS` est actif. |
| `SITE_DOMAIN` | non | Domaine public, si différent du premier hôte autorisé. |
| `ANALYTICS` | non | `true` pour activer le code de suivi. |
| `DJANGO_ADMINS` | non | `Nom <adresse>` séparés par des virgules (destinataires des erreurs 500). |
| `DJANGO_SERVER_EMAIL`, `DJANGO_DEFAULT_FROM_EMAIL` | non | Adresses d'expédition. |
| `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, `EMAIL_USE_TLS` | non | SMTP. |
| `RECAPTCHA_PUBLIC_KEY`, `RECAPTCHA_PRIVATE_KEY` | oui en pratique | Clés reCAPTCHA v2 du site. |
| `DJANGO_SECURE_PROXY_SSL_HEADER` | non | `true` si le proxy envoie `X-Forwarded-Proto` (et l'écrase toujours). |
| `DJANGO_SECURE_HSTS_SECONDS` | non | Défaut 0. À augmenter progressivement (300, 86400, puis 31536000). |
| `DJANGO_LOG_LEVEL` | non | Niveau de journalisation (défaut `INFO` pour `django`, `WARNING` ailleurs). |
| `GUNICORN_WORKERS`, `PORT` | non | Réglages gunicorn de l'image (défauts 3 et 8000). |

`settings_production` active `SecurityMiddleware`, les cookies `Secure` et `X-Content-Type-Options: nosniff`. La
redirection HTTP vers HTTPS est laissée au reverse proxy.

## Secrets GitHub

À créer dans *Settings > Environments > production > Environment secrets* :

| Secret | Contenu |
| --- | --- |
| `DEPLOY_HOST` | Nom d'hôte ou IP du serveur (placeholder : `serveur.example.org`). |
| `DEPLOY_USER` | Utilisateur SSH de déploiement. |
| `DEPLOY_SSH_KEY` | Clé privée dédiée au déploiement (format OpenSSH). |
| `DEPLOY_KNOWN_HOSTS` | Sortie de `ssh-keyscan -t ed25519 <hôte>`, vérifiée **hors bande** : l'empreinte est contrôlée, jamais de `StrictHostKeyChecking=no`. |
| `DEPLOY_PATH` | Répertoire de déploiement sur le serveur (placeholder : `/srv/lexpage`). |

Le `GITHUB_TOKEN` suffit pour publier sur GHCR (`packages: write` est accordé au seul job `publish`).

### Environment `production` et approbation manuelle

*Settings > Environments > New environment > `production`* :
- *Required reviewers* : au moins un mainteneur (c'est cette approbation qui bloque le job `deploy`) ;
- *Deployment branches and tags* : limiter aux tags `v*` (et à `master` si les lancements manuels sont souhaités) ;
- y placer les secrets ci-dessus.

## Reverse proxy

L'image ne sert **pas** les fichiers statiques (pas de WhiteNoise) : le reverse proxy doit les servir depuis le
répertoire de l'hôte `LEXPAGE_STATIC_DIR` (monté par `static-sync`), et les médias depuis `LEXPAGE_MEDIA_DIR`.
Les noms de fichiers statiques contiennent un hash de contenu (`ManifestStaticFilesStorage`) : ils peuvent être
mis en cache indéfiniment. Exemple nginx :

```nginx
server {
    listen 443 ssl;
    server_name www.example.org;
    # ssl_certificate ... ;

    location /static/ {
        alias /srv/lexpage/static_pub/;
        add_header Cache-Control "public, max-age=31536000, immutable";
    }
    location /media/ {
        alias /srv/lexpage/media_pub/;
        add_header Cache-Control "public, max-age=3600";
    }
    location / {
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    }
}
```

`static-sync` copie les statiques de façon additive : les anciens fichiers hachés restent donc disponibles pour les
pages encore en cache et pour un retour arrière.

## Retour arrière manuel

Les images des versions précédentes restent sur GHCR.

- Depuis GitHub : *Actions > Déploiement > Run workflow*, renseigner `image_tag` (par exemple `v1.2.2`).
  L'image n'est pas reconstruite.
- Directement sur le serveur : `cd /srv/lexpage && ./deploy.sh ghcr.io/alexandredecan/lexpage:v1.2.2`.

Attention : `deploy.sh` rejoue `migrate`, qui ne défait pas les migrations. Si une migration de la version défaillante
n'est pas compatible avec l'ancien code, restaurer d'abord la sauvegarde horodatée (`backups/lexpage-*.dump`,
`pg_restore --clean --if-exists`). `deploy.sh` revient automatiquement à l'image précédente (`.current-image`) si le
smoke test échoue.

## Smoke test

Après `up -d`, `deploy.sh` vérifie : `/` répond 200, une page de blog (archives du mois) répond 200 et le fichier
`css/style.css` haché listé dans `staticfiles.json` existe dans `LEXPAGE_STATIC_DIR`.

## Premier déploiement : liste de contrôle

1. Créer le répertoire de déploiement, `lexpage.env` et les répertoires `static_pub` / `media_pub`.
2. Configurer le reverse proxy et le certificat.
3. Créer l'environment `production` et les secrets.
4. Publier un tag `vX.Y.Z` après fusion, puis approuver le déploiement.
5. Augmenter `DJANGO_SECURE_HSTS_SECONDS` progressivement une fois HTTPS validé.

Le serveur actuel peut continuer à utiliser un `settings_prod.py` local (ignoré par Git) tant que cette procédure
n'est pas adoptée.
