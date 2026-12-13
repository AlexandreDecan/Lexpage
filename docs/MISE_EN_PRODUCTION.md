# Runbook : mise en production de Lexpage v4.4.0 (réinstallation complète du serveur)

Checklist exécutable pour passer de l'ancien site (Python 3.6, Django 2.0, gunicorn 19, `django-redis-cache`,
`settings_prod.py` local, PostgreSQL 9.6 selon le mainteneur) à la nouvelle pile (Python 3.14, Django 5.2, image Docker
construite sur le serveur, PostgreSQL 19 sur l'hôte). Procédure courante de mise à jour : [DEPLOIEMENT.md](DEPLOIEMENT.md).

> Placeholders : `serveur.example.org`, `www.example.org`, `/srv/lexpage`, `deploy` (utilisateur), `lexpage` (rôle et
> base). Aucune valeur réelle, aucun secret et aucun dump ne doit entrer dans le dépôt.

## Contexte et décisions

- **Le même serveur est entièrement réinstallé** (nouvelle distribution). L'ancien système **disparaît** : il n'y a pas de
  retour arrière vers l'ancienne application par un simple basculement.
- **Pas de snapshot possible chez l'hébergeur.** La stratégie est définitivement **« corriger et avancer »** : les seuls
  filets de sécurité sont (1) des **sauvegardes complètes copiées hors du serveur et vérifiées** (section 2), et (2) une
  **répétition complète de l'installation sur une VM temporaire** avec le dump réel, avant de toucher au serveur
  (section 1.5, fortement recommandée : c'est ce qui remplace le retour arrière).
- **D'autres services tournent sur ce serveur.** Leur migration est hors périmètre de ce runbook, mais ils doivent être
  inventoriés et sauvegardés avant la réinstallation (voir la section 1.4).
- **Nouvelle distribution : probablement CentOS Stream ou Fedora Server** (famille RHEL, `dnf`, SELinux en mode
  *enforcing*, `firewalld`). Toutes les commandes d'installation de ce runbook sont écrites pour cette famille.
  *Debian et Ubuntu restent possibles* : les étapes sont les mêmes avec `apt`, le dépôt apt de PGDG pour PostgreSQL 19,
  `ufw` ou `nftables` à la place de `firewalld`, et sans les contraintes SELinux.
- **Déploiement manuel** : pas de GitHub Actions de déploiement, pas de secrets GitHub, pas d'*environment*. On clone le
  dépôt sur le serveur, on se place sur le tag et on lance `deploy/update.sh`.
- **Premier tag de production : `v4.4.0`**, créé par le mainteneur **après** la fusion de `update/modernisation` dans
  `master` (aucun workflow ne réagit aux tags).
- **PostgreSQL cible : 19** (sortie le 2026-11-19), installé sur l'hôte, hors Docker, depuis le **dépôt officiel PGDG**
  (section 3.5). Django 5.2 n'a été validé sur PostgreSQL 19 que par la répétition de ce dépôt (`rehearse-migration.yml`)
  et l'entrée non bloquante de `ci.yml`.
- **Nouvelle `DJANGO_SECRET_KEY`**, **nouvelles clés reCAPTCHA v2** : voir la section 1.3. Conséquence : tout le monde
  doit se reconnecter une fois (section 6).
- **Sous-réseau Docker fixe** (`172.30.249.0/24`, variable `LEXPAGE_DOCKER_SUBNET`) : `pg_hba.conf` et le pare-feu ciblent
  précisément ce réseau.

### PostgreSQL 19 : points tirés des notes de version

Source : [notes de version de PostgreSQL 19](https://www.postgresql.org/docs/19/release-19.html), lues par le mainteneur.

| Changement dans PostgreSQL 19 | Impact sur Lexpage | Action |
| --- | --- | --- |
| L'authentification par mot de passe **`md5` fonctionne encore mais émet un avertissement** (dépréciée depuis PostgreSQL 18). | Aucun : ce runbook n'utilise que `scram-sha-256` (rôle et `pg_hba.conf`), ce que la répétition vérifie (aucune règle `md5`, mot de passe stocké en SCRAM). | Ne jamais créer de règle `md5`. |
| **`standard_conforming_strings` est désormais toujours `on`.** Un dump fait avec un `pg_dump` antérieur à 19 alors que ce réglage était `off` **ne se charge pas** dans PostgreSQL 19. | **Risque réel pour la restauration** du dump de l'ancien serveur. | **Vérifier sur l'ancien serveur** : `SHOW standard_conforming_strings;` doit valoir `on` (défaut depuis PostgreSQL 9.1 ; la répétition utilise 9.6 avec ce défaut). Sinon, refaire le dump avec les outils 19 (section 2). Vérification en 1.2, test de restauration en 2. |
| L'encodage **`MULE_INTERNAL` est supprimé.** | Sans objet si la base est en UTF8, ce qui est exigé. | Vérifier `SHOW server_encoding;` sur l'ancien serveur (1.2) et créer la nouvelle base en `UTF8` (3.5). |
| La recherche plein texte utilise le **fournisseur de locale de la base**. | **Sans objet** : le code de Lexpage n'utilise ni `tsvector`, ni `SearchVector`, ni `django.contrib.postgres` (vérifié par `grep` dans `app/`) ; la recherche du site est faite par des filtres Django classiques (`commons/search.py`). | Aucune. |
| Suppression de l'authentification **RADIUS** ; **JIT désactivé par défaut**. | Aucun (ni l'un ni l'autre n'est utilisé). | Aucune. |

### Durées estimées (à confirmer par les répétitions)

| Phase | Durée indicative | Interruption du site |
| --- | --- | --- |
| Préparation (J-14 à J-1), dont la répétition sur VM temporaire (1 journée) | quelques jours répartis | non |
| Sauvegarde finale + vérification + copie hors serveur | 45 à 90 min | oui (ancienne application arrêtée) |
| Réinstallation du système et installation de la pile | 2 à 4 h | oui |
| Restauration, premier déploiement, vérifications | 1 à 2 h (build Docker : 5 à 10 min) | oui |
| **Fenêtre de maintenance totale à annoncer** | **6 à 8 h** (prévoir une marge ; la répétition sur VM donne les durées réelles) | |

## 1. Préparation (J-14 à J-1), sans interruption de service

### 1.1 Répéter la migration sur un dump réel

Sur une machine de confiance avec Docker (pas sur le serveur de production), avec un dump récent
(`pg_dump -Fc`) de la base actuelle :

```sh
git clone https://github.com/AlexandreDecan/lexpage.git && cd lexpage && git checkout update/modernisation
scripts/rehearse_migration.sh --dump /chemin/vers/prod.dump --targets "19"
```

Le dump (`*.dump`, `*.sql`, `*.sql.gz` sont dans `.gitignore`) ne doit jamais être commité. Le script restaure le dump dans
PostgreSQL 19, lance `deploy/update.sh` (sauvegarde, build de l'image `prod`, migrations, démarrage, smoke test),
compare les comptages de lignes avant et après, vérifie l'encodage, SCRAM et le sous-réseau fixe du réseau compose, et
écrit `artifacts/rehearsal/report-pg19.md` avec la **durée réelle de chaque migration**. Relever ces durées pour
dimensionner la fenêtre. Sans mot de passe connu, fournir `--login-user` et `--login-password` pour tester la connexion
(sinon seules les pages publiques le sont). Cette répétition ne dit rien de la distribution cible, du pare-feu, de
SELinux ni du reverse proxy : c'est le rôle de la section 1.5.

### 1.2 Relevé de l'existant (à consigner dans un document privé)

Sur l'**ancien** serveur :

- [ ] Version de PostgreSQL : `SELECT version();` (attendu 9.6.x) et `SHOW server_encoding;` (attendu `UTF8`) ;
- [ ] **`SHOW standard_conforming_strings;` : doit valoir `on`** (section « PostgreSQL 19 » ci-dessus). Si c'est `off`,
      le dump devra être refait avec les outils 19 (section 2, étape 2) ;
- [ ] Taille de la base : `SELECT pg_size_pretty(pg_database_size('<base>'));`
- [ ] Taille de `static_pub/images/avatars` (les avatars envoyés par les utilisateurs sont stockés **dans `static_pub`**,
      pas dans `media_pub`) et de `media_pub` : `du -sh` ;
- [ ] Configuration du reverse proxy (vhosts, redirections HTTP vers HTTPS, en-têtes de cache, `alias` des statiques) ;
- [ ] Certificats TLS (Let's Encrypt ? méthode et fichiers de renouvellement) ;
- [ ] Tâches cron (`crontab -l` de chaque utilisateur, `/etc/cron.*`, timers systemd) : le code contient les commandes
      `send_by_mail` (e-mails de notifications en attente, passage horaire, envoi à 12 h), `publish_next_post`
      (publication planifiée des billets, voir la fréquence dans l'ancien crontab) et `clean` (suppression des
      inscriptions non activées et expirées, **corrigée** dans cette PR). Les recréer (section 4) ;
- [ ] Ancien `settings_prod.py` (copie hors du serveur, **jamais dans Git**) ;
- [ ] Domaines et noms d'hôte servis, enregistrements DNS (TTL à abaisser à J-2).

### 1.3 Secrets et réglages : `settings_prod.py` vers `lexpage.env`

#### Table de correspondance

| Ancien réglage (`settings_prod.py`) | Variable de `deploy/lexpage.env` | Remarque |
| --- | --- | --- |
| `SECRET_KEY` | `DJANGO_SECRET_KEY` | **Nouvelle clé**, générée pour la nouvelle installation (ci-dessous). Ne pas réutiliser l'ancienne. |
| `ALLOWED_HOSTS` | `DJANGO_ALLOWED_HOSTS` | Séparés par des virgules ; le premier sert aussi de `SITE_DOMAIN` et au smoke test. |
| *(nouveau)* | `DJANGO_CSRF_TRUSTED_ORIGINS` | Obligatoire : origines avec schéma, p. ex. `https://www.example.org`. |
| `DATABASES` (`NAME`, `USER`, `PASSWORD`) | `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD` | `POSTGRES_HOST=host.docker.internal`, `POSTGRES_PORT=5432`. Nouveau mot de passe, stocké en SCRAM. |
| `CACHES` (`django-redis-cache`) | `REDIS_LOCATION=redis:6379` | Redis est fourni par le compose, neuf : rien à migrer. |
| `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, `EMAIL_USE_TLS`, `EMAIL_USE_SSL` | idem | Reprendre la configuration SMTP à l'identique (et la tester, section 5). Port 587 : `EMAIL_USE_TLS=true` ; port 465 : `EMAIL_USE_SSL=true` (jamais les deux). |
| `ADMINS` / `MANAGERS` | `DJANGO_ADMINS` | Format `Nom <adresse>,...` : destinataires des erreurs 500. |
| `SERVER_EMAIL`, `DEFAULT_FROM_EMAIL` | `DJANGO_SERVER_EMAIL`, `DJANGO_DEFAULT_FROM_EMAIL` | |
| `RECAPTCHA_PUBLIC_KEY`, `RECAPTCHA_PRIVATE_KEY` | idem | **Nouvelles clés** reCAPTCHA v2 « case à cocher » (ci-dessous). **Les deux sont obligatoires** : l'application refuse de démarrer si l'une manque (plus de repli sur l'ancienne clé publique de `settings_common.py`). |
| `ANALYTICS` | `ANALYTICS=false` | **Désactivée** : le mainteneur abandonne l'analytics après la migration (le code du gabarit est conservé). Ne pas migrer le service `analytics.lexpage.net` (section 1.4). |
| `SITE_DOMAIN` | idem | Facultatif (défaut : le premier hôte de `DJANGO_ALLOWED_HOSTS`). |
| `DEBUG`, `STATIC_ROOT`, `MEDIA_ROOT`, `LOGGING` | *(supprimés)* | Fixés par `settings_production` (logs sur la sortie standard des conteneurs). |
| *(nouveau)* | `DJANGO_SECURE_PROXY_SSL_HEADER` (vrai par défaut, rien à écrire), `DJANGO_SECURE_HSTS_SECONDS=0` | Django se fie à `X-Forwarded-Proto` envoyé par nginx (qui l'écrase : voir l'exemple de [DEPLOIEMENT.md](DEPLOIEMENT.md#reverse-proxy)). Mettre `DJANGO_SECURE_PROXY_SSL_HEADER=false` seulement sans proxy HTTPS (VM de répétition en HTTP direct). HSTS à 0 au départ, voir la section 8. |

La liste complète des variables est dans [DEPLOIEMENT.md](DEPLOIEMENT.md), et **`deploy/lexpage.env.example`** en est un
modèle commenté (variables obligatoires, facultatives et leurs défauts, valeurs factices : aucun secret). Préparer
`lexpage.env` hors du serveur à partir de ce modèle (gestionnaire de secrets) et le copier en `chmod 600` après la
réinstallation :

```sh
cp deploy/lexpage.env.example deploy/lexpage.env && chmod 600 deploy/lexpage.env   # puis remplacer les « CHANGE_ME »
```

Les réglages du serveur (chemins, port, sous-réseau Docker) vont dans `deploy/.env`, modèle `deploy/env.example`.

#### Méthode pour relire l'ancien `settings_prod.py`

Le mainteneur fait lui-même la correspondance. Méthode suggérée, sur une **copie** du fichier hors du serveur :

1. Lister les réglages définis, sans afficher les valeurs secrètes :
   ```sh
   grep -n -E '^[A-Z_]+ *=' settings_prod.py | sed -E 's/=.*/= .../'
   ```
   puis lire les blocs multilignes (`DATABASES`, `CACHES`, `LOGGING`, `ADMINS`) à la main. Si le fichier fait
   `from settings_common import *` (ou équivalent), les réglages hérités ne sont pas dans ce fichier : ils sont dans
   `app/settings_common.py` de la nouvelle version, ce qui est voulu.
2. Pour chaque réglage, le classer : **à reporter** dans `lexpage.env` (selon la table), **remplacé** (`SECRET_KEY`,
   reCAPTCHA : nouvelles valeurs), ou **abandonné** (réglage désormais fixé par `settings_production`).
3. À vérifier en particulier :
   - **base** : nom, rôle, hôte et port ; le mot de passe est **nouveau** (rôle recréé en SCRAM, section 3.5) ;
   - **e-mail / SMTP** : hôte, port, utilisateur, mot de passe, `EMAIL_USE_TLS` ou `EMAIL_USE_SSL`, adresses d'expédition
     (`SERVER_EMAIL`, `DEFAULT_FROM_EMAIL`) ; le SMTP est utilisé par l'inscription, la réinitialisation de mot de
     passe, `send_by_mail` et les rapports d'erreur ;
   - **`ADMINS`** (et `MANAGERS`) : qui reçoit les erreurs 500 ;
   - **domaine** : `ALLOWED_HOSTS`, `SITE_DOMAIN`, schéma HTTPS, origines CSRF ;
   - **analytics** : `ANALYTICS=false` dans `lexpage.env` (décision du mainteneur) ;
   - tout **réglage inconnu** de la nouvelle version (`INSTALLED_APPS`, `MIDDLEWARE`, chemins locaux, `TEMPLATES`
     modifiés, services tiers) : à examiner, il signale souvent une personnalisation à reprendre dans le code ou à
     abandonner.
4. Conserver la copie chiffrée du fichier hors serveur jusqu'à la stabilisation (section 8).

#### Nouvelle `DJANGO_SECRET_KEY`

Générer une clé **pour la nouvelle installation**, sur n'importe quelle machine de confiance (jamais dans Git) :

```sh
python3 -c 'import secrets; print(secrets.token_urlsafe(64))'
# ou, une fois l'image construite (elle contient Python) :
docker run --rm lexpage:<tag> python -c 'import secrets; print(secrets.token_urlsafe(64))'
```

La placer dans `lexpage.env` (`DJANGO_SECRET_KEY=...`) et dans le gestionnaire de secrets. Effet : **toutes les sessions
sont invalidées**, chaque utilisateur doit se reconnecter une fois ; les liens de réinitialisation de mot de passe émis
avant la migration sont aussi invalides.

#### Nouvelles clés reCAPTCHA v2 « case à cocher »

Lexpage utilise le widget `ReCaptchaV2Checkbox` (formulaire d'inscription). Créer **de nouvelles clés** pour le domaine
de production (les anciennes ne sont pas réutilisées) :

1. Ouvrir la console reCAPTCHA de Google avec le compte du mainteneur. Google a rattaché la gestion des clés à la
   console Google Cloud (projet Google Cloud) : se référer à la documentation officielle
   ([créer des clés reCAPTCHA pour un site web](https://docs.cloud.google.com/recaptcha/docs/create-key-website),
   [correspondance entre l'ancienne console et la console Cloud](https://docs.cloud.google.com/recaptcha/docs/reconcile-legacy-terminology)),
   dont l'interface a changé ces dernières années : **à vérifier lors de la création**.
2. Créer une clé : un nom (p. ex. « Lexpage production »), type **reCAPTCHA v2 → « Je ne suis pas un robot »
   (case à cocher)** (pas v3, pas « invisible »), plateforme *Site web*.
3. **Domaines** : `www.example.org` (et le domaine nu, si servi). Ajouter temporairement le domaine ou `localhost` d'une
   éventuelle VM de répétition seulement si l'on veut y tester l'inscription, puis le retirer.
4. Récupérer la **clé de site** (publique) et la **clé secrète** : ce sont `RECAPTCHA_PUBLIC_KEY` et
   `RECAPTCHA_PRIVATE_KEY`. `django-recaptcha` vérifie les réponses avec l'API classique `siteverify` et une clé
   secrète : s'assurer que la clé créée fournit bien une clé secrète utilisable avec cette API (la documentation
   Google ci-dessus décrit la différence entre clés classiques et clés Enterprise).
5. Tester l'inscription **avant** de retirer la page de maintenance (section 5). Une clé mal configurée (mauvais
   domaine, mauvais type) fait échouer toutes les inscriptions, sans autre symptôme qu'un message de captcha invalide.

### 1.4 Autres services du serveur

Leur migration est **hors périmètre**. Avant la réinstallation, les inventorier et les sauvegarder.

**Analytics** : le mainteneur désactivera l'analytics après la migration. Le service `analytics.lexpage.net` (s'il tourne
sur ce serveur) **n'est donc pas à migrer** ; si l'on souhaite garder ses statistiques, il suffit d'en **archiver les
données** (base et fichiers) avec les autres sauvegardes de cette section, sans le réinstaller. Côté Lexpage, `ANALYTICS=false`
(le code du gabarit reste en place, inactif).

| Service | Données et configuration à sauvegarder | Sauvegarde faite le | Copie hors serveur vérifiée |
| --- | --- | --- | --- |
| *(à compléter : nom, version, rôle)* | | | |
| | | | |

À relever aussi : services systemd actifs (`systemctl list-units --type=service --state=running`), ports ouverts
(`ss -tlnp`), bases de données autres que Lexpage (`psql -l`), répertoires `/etc`, `/var/www`, `/srv`, `/home`, `/opt`,
`/var/lib`, certificats, clés SSH, tâches cron, DNS et e-mail éventuellement hébergés.

### 1.5 Répétition complète de l'installation sur une VM temporaire (fortement recommandée)

**Sans snapshot, c'est le seul filet de sécurité.** Il s'agit de dérouler ce runbook (sections 3 à 5) **de bout en bout**
sur une machine jetable, avec le **dump réel**, avant de toucher au serveur. Tout problème découvert ici (paquet
introuvable, `pg_hba.conf`, pare-feu, SELinux, droits des répertoires, durée des migrations) est corrigé gratuitement ;
sur le serveur réel, il coûterait des heures de fenêtre de maintenance, sans retour possible.

- **Machine** : la **même distribution et la même version** que celle prévue pour le serveur (CentOS Stream ou Fedora
  Server), en VM locale (libvirt/KVM, VirtualBox, Multipass, etc.) ou louée quelques heures chez un hébergeur facturé à
  l'heure. Ressources comparables au serveur (au moins 2 vCPU, 4 Go de RAM, disque pour le dump et le build Docker).
  **SELinux en *enforcing*, `firewalld` actif, exactement comme sur le serveur** : sinon la répétition ne prouve rien
  sur les points les plus risqués.
- **Données** : le dump réel (`pg_dump -Fc`, pris selon la section 2) et une copie des avatars. Ce sont des **données
  personnelles** (adresses e-mail, hachages de mots de passe) : disque chiffré ou VM locale de préférence ; si la VM est
  louée, la détruire (disque compris) à la fin et supprimer toute copie du dump. Ne jamais l'exposer publiquement.
- **Configuration** : un `lexpage.env` de répétition (`DJANGO_ALLOWED_HOSTS` = nom ou IP de la VM, **SMTP désactivé ou
  pointé vers un puits** pour ne **jamais envoyer de vrais e-mails** aux utilisateurs, clés reCAPTCHA de test ou
  inscription non testée, `DJANGO_SECURE_PROXY_SSL_HEADER=false` si l'on reste en HTTP direct, sans nginx). **Ne pas** créer les tâches
  planifiées avec la vraie configuration SMTP (`send_by_mail`).
- **Déroulé** : sections 3 (installation de la pile), puis 4 (restauration du dump, avatars, premier déploiement), puis
  la liste de la section 5 (par `curl` ou par un navigateur sur la VM / via un tunnel SSH). Vérifier en plus :
  - [ ] `getenforce` renvoie `Enforcing`, et `ausearch -m avc -ts recent` ne montre **aucun refus inattendu** après le
        premier déploiement, l'envoi d'un avatar et une lecture de statiques par nginx (voir la section 3.6) ;
  - [ ] le conteneur `web` **et la sauvegarde** (service `pgtools`) joignent PostgreSQL (`pg_hba.conf` limité à
        `172.30.249.0/24`, pare-feu, `listen_addresses`) : `deploy/check.sh` sans `[ÉCHEC]`, y compris **après un
        redémarrage de la VM** (PostgreSQL démarre après Docker) ;
  - [ ] les statiques et les avatars sont servis par nginx, l'envoi d'un avatar fonctionne, **et des avatars `.jpg`, `.gif`
        et `.png` (envoyés sous le nom `<utilisateur>.upload`) s'affichent** : le bloc nginx des avatars sert tout en
        `image/png` (`default_type`), les navigateurs reconnaissant le vrai format d'après le contenu ;
  - [ ] `deploy/update.sh` une **seconde fois** (idempotence), `deploy/backup.sh`, une **restauration** de cette
        sauvegarde, `deploy/update.sh --rollback` ;
  - [ ] les trois tâches planifiées (section 4.4) s'exécutent à la main (`systemctl start lexpage-send_by_mail.service`,
        etc., avec le SMTP neutralisé) ;
  - [ ] relever **la durée réelle** de chaque phase pour la fenêtre annoncée.
- **Ce que la VM ne prouve pas** : le DNS, les certificats Let's Encrypt (sauf avec un nom de domaine de test), les
  e-mails sortants réels, reCAPTCHA (domaine), la charge réelle, les autres services du serveur.
- **À la fin** : reporter dans ce runbook toute correction nécessaire, puis détruire la VM et le dump.

**Critère de passage (go / no-go avant d'effacer le serveur)** : la répétition a réussi de bout en bout **sans
intervention non documentée**, les sauvegardes finales sont vérifiées hors du serveur (section 2), et l'ordre d'exécution
est connu par le mainteneur.

### 1.6 Éléments GitHub

Il n'y a **plus** d'*environment* `production`, de secrets `DEPLOY_*` ni de workflow de déploiement (ils n'ont
probablement jamais été créés : les supprimer s'ils existent). À faire :

- [ ] Fusionner `update/modernisation` dans `master` (texte de PR prêt : [PR_MODERNISATION.md](PR_MODERNISATION.md)) ;
- [ ] Choisir et annoncer le tag : **`v4.4.0`** (à créer seulement après la fusion, sur le commit validé) ;
- [ ] Restreindre la création des tags `v*` aux mainteneurs (*Settings > Rules*) ;
- [ ] Après la fusion, lancer **une fois** `audit.yml` et `rehearse-migration.yml` en manuel (*Run workflow*) : ils ne sont
      lançables à la main qu'une fois présents sur `master`.

### 1.7 Préparer le matériel de bascule

- [ ] Copie hors serveur de `lexpage.env` prêt (nouvelle clé secrète, nouvelles clés reCAPTCHA), de la clé SSH de
      déploiement et de la configuration nginx ;
- [ ] Texte de la page de maintenance et message d'annonce aux utilisateurs ;
- [ ] Liste de pages à parcourir pour la vérification des 4 thèmes (section 5) ;
- [ ] Accès à la console de l'hébergeur (réinstallation, console de secours).

## 2. Sauvegarde finale, en début de fenêtre de maintenance

Sans snapshot, **ces sauvegardes sont la seule copie de l'ancien site** une fois le disque effacé. Elles doivent être
**complètes**, **copiées hors du serveur** (idéalement à deux endroits distincts) et **vérifiées** avant tout effacement.

1. **Page de maintenance** (ou arrêt de l'ancienne application) pour figer les écritures.
2. **Sauvegardes** (adapter les noms ; exécuter sur l'ancien serveur) :
   ```sh
   umask 077; mkdir -p /root/final-backup && cd /root/final-backup
   pg_dump -Fc -U <role> -h localhost -f lexpage.dump <base>
   pg_dumpall --globals-only -U postgres -f globals.sql
   tar czf media_pub.tgz -C <répertoire du site>/app media_pub
   tar czf static_avatars.tgz -C <répertoire du site>/app static_pub/images/avatars
   tar czf config.tgz /etc/nginx /etc/letsencrypt /etc/cron* /var/spool/cron <chemin de settings_prod.py> /etc/systemd/system
   # + les données et la configuration des autres services (section 1.4)
   sha256sum * > SHA256SUMS
   ```
   **Si `SHOW standard_conforming_strings;` ne valait pas `on`** (section 1.2), refaire le dump de la base avec les
   outils 19, par exemple avec un conteneur `postgres:19` pointé vers l'ancien serveur (depuis une machine qui a Docker
   et qui joint l'ancien serveur ; vérifier dans la documentation de `pg_dump` 19 qu'il accepte un serveur 9.6) :
   ```sh
   docker run --rm -e PGPASSWORD='<mot de passe>' postgres:19 \
     pg_dump -Fc -h <ancien serveur> -U <role> <base> > lexpage.dump
   ```
3. **Copie hors du serveur**, puis **vérification** sur la destination :
   ```sh
   rsync -av /root/final-backup/ <destination hors serveur>:lexpage-final-backup/
   # sur la destination :
   cd lexpage-final-backup && sha256sum -c SHA256SUMS      # toutes les lignes « OK »
   pg_restore --list lexpage.dump | head                   # l'archive doit être lisible
   tar tzf static_avatars.tgz | head; tar tzf media_pub.tgz | head; tar tzf config.tgz | head
   ```
   Faire une **seconde copie** vers un autre support ou un autre prestataire, et recalculer les sommes de contrôle
   à cet endroit aussi.
4. **Test de restauration dans un conteneur PostgreSQL 19 jetable** (sur la machine hors serveur, avec Docker) ; c'est ce
   qui prouve que le dump se recharge réellement dans 19 (`standard_conforming_strings`, encodage, schéma) :
   ```sh
   cd lexpage-final-backup
   docker run -d --rm --name pgtest -e POSTGRES_PASSWORD=test -v "$PWD":/backup:ro,z postgres:19
   until docker exec pgtest pg_isready -U postgres; do sleep 1; done
   docker exec pgtest createdb -U postgres -E UTF8 -T template0 lexpage
   docker exec pgtest sh -c "pg_restore --list /backup/lexpage.dump \
     | grep -v -E ' SCHEMA - public |EXTENSION - plpgsql|COMMENT - EXTENSION plpgsql' > /tmp/restore.list \
     && pg_restore -U postgres -d lexpage --no-owner --no-acl --exit-on-error -L /tmp/restore.list /backup/lexpage.dump"
   docker exec pgtest psql -U postgres -d lexpage -c 'SELECT count(*) FROM auth_user;'   # comparer avec l'ancien serveur
   docker stop pgtest
   ```
   Comparer quelques comptages (utilisateurs, billets, messages du board) avec l'ancien serveur. La répétition de la
   section 1.1 (et celle de 1.5) à partir de ce dump final est idéale si le temps le permet.

**Point de non-retour : ne pas réinstaller tant que (a) les sommes de contrôle sont vérifiées hors du serveur, (b)
`pg_restore --list` lit le dump, (c) le test de restauration a réussi, et (d) la répétition sur VM (1.5) a réussi.**

## 3. Réinstallation et installation de la pile

Les services des autres applications sont hors périmètre : les réinstaller selon leurs propres procédures. Les commandes
ci-dessous sont celles de la famille RHEL (CentOS Stream, Fedora Server) ; les exécuter en `root` ou avec `sudo`.

1. **Nouvelle distribution.** Mises à jour (`dnf upgrade --refresh`, puis redémarrage si le noyau change), nom d'hôte
   (`hostnamectl set-hostname`), heure (`chronyd` est actif par défaut), langue UTF-8 (`localectl set-locale
   LANG=C.UTF-8`, ou `fr_FR.UTF-8` après `dnf install glibc-langpack-fr`). **Laisser SELinux en *enforcing***
   (`getenforce`) : ne pas le désactiver.
   ```sh
   dnf install -y git curl tar rsync
   ```
2. **Pare-feu (`firewalld`)** : autoriser SSH, HTTP et HTTPS ; **ne pas** exposer 5432 ni 8000 publiquement :
   ```sh
   systemctl enable --now firewalld
   firewall-cmd --permanent --add-service=ssh --add-service=http --add-service=https
   firewall-cmd --reload && firewall-cmd --list-all
   ```
   L'accès de Docker à PostgreSQL est traité au point 5 (après l'installation de Docker et de PostgreSQL).
   **Docker et firewalld interagissent** : Docker écrit ses propres règles `iptables`/`nftables` (et, sur les versions
   récentes avec firewalld, crée une zone `docker`). Les ports publiés par Docker (`127.0.0.1:8000` ici : local
   seulement) ne passent pas par `firewall-cmd --add-port`. Après toute modification du pare-feu, **redémarrer
   Docker** (`systemctl restart docker`) si les conteneurs perdent leur accès réseau, puis vérifier avec
   `docker run --rm curlimages/curl -sI https://example.org` (sortie réseau des conteneurs).
3. **Docker CE (dépôt officiel Docker), et non Podman.** Sur CentOS et Fedora, **Podman est souvent installé par
   défaut**, et le paquet **`podman-docker`** fournit une fausse commande `docker` qui appelle Podman : il faut l'éviter
   ou le retirer, sinon `docker compose` et `deploy/update.sh` ne se comportent pas comme prévu. Ce runbook suppose
   **Docker CE** :
   ```sh
   dnf remove -y podman-docker          # sans erreur s'il n'est pas installé ; Podman lui-même peut rester installé
   # (en cas de conflit à l'installation de Docker avec podman/buildah/runc : dnf remove -y podman buildah)
   dnf install -y dnf-plugins-core
   # CentOS Stream / RHEL :
   dnf config-manager --add-repo https://download.docker.com/linux/centos/docker-ce.repo
   # Fedora Server (dnf5) :
   #   dnf config-manager addrepo --from-repofile=https://download.docker.com/linux/fedora/docker-ce.repo
   dnf install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
   systemctl enable --now docker
   docker run --rm hello-world && docker compose version
   ```
   Les commandes exactes dépendent de la version de la distribution : les confronter à
   <https://docs.docker.com/engine/install/centos/> ou <https://docs.docker.com/engine/install/fedora/>. Contrôle :
   `docker --version` doit afficher « Docker version », pas « podman ».
4. **Utilisateur de déploiement** (`deploy`), clé SSH, membre du groupe `docker` (le groupe existe après l'installation
   de Docker) :
   ```sh
   useradd -m deploy && usermod -aG docker deploy
   install -d -m 700 -o deploy -g deploy /home/deploy/.ssh      # puis y copier la clé publique dans authorized_keys
   ```
5. **PostgreSQL 19 depuis le dépôt officiel PGDG.** Les paquets de la distribution ne proposent en général pas encore
   PostgreSQL 19. **À vérifier sur la page <https://www.postgresql.org/download/linux/redhat/>** (noms de paquets, URL du
   dépôt, version de la distribution) avant d'exécuter :
   ```sh
   # CentOS Stream / RHEL (rpm -E %rhel donne la version majeure) :
   dnf install -y https://download.postgresql.org/pub/repos/yum/reporpms/EL-$(rpm -E %rhel)-x86_64/pgdg-redhat-repo-latest.noarch.rpm
   dnf -qy module disable postgresql          # CentOS/RHEL : désactive le module PostgreSQL de la distribution
   # Fedora Server :
   #   dnf install -y https://download.postgresql.org/pub/repos/yum/reporpms/F-$(rpm -E %fedora)-x86_64/pgdg-fedora-repo-latest.noarch.rpm
   dnf install -y postgresql19-server
   # initdb en UTF8, mots de passe SCRAM, socket local en « peer » :
   PGSETUP_INITDB_OPTIONS="--encoding=UTF8 --auth-host=scram-sha-256 --auth-local=peer" /usr/pgsql-19/bin/postgresql-19-setup initdb
   systemctl enable --now postgresql-19
   ```
   Le service s'appelle `postgresql-19`, les données sont dans **`/var/lib/pgsql/19/data/`** (`postgresql.conf`,
   `pg_hba.conf`) et les binaires dans `/usr/pgsql-19/bin/` (utiliser ce chemin pour `psql`, `pg_restore`). Ensuite, la
   configuration de [DEPLOIEMENT.md](DEPLOIEMENT.md#postgresql-sur-lhôte-joint-depuis-docker) :
   - `postgresql.conf` : `listen_addresses = 'localhost,172.17.0.1'` (adresse du pont Docker par défaut, vers laquelle
     `host.docker.internal` pointe) ; `password_encryption = 'scram-sha-256'` ; PostgreSQL doit démarrer **après
     Docker** (cette adresse n'existe qu'une fois Docker démarré) :
     ```sh
     systemctl edit postgresql-19        # puis saisir :  [Unit]  /  After=docker.service
     ```
   - `pg_hba.conf` : une règle `scram-sha-256` limitée au **sous-réseau fixe** du réseau compose, sans règle `md5` :
     ```
     host  lexpage  lexpage  172.30.249.0/24  scram-sha-256
     ```
     (si `LEXPAGE_DOCKER_SUBNET` est modifié dans `deploy/.env`, utiliser la même valeur) ;
   - **`firewalld`** : autoriser ce sous-réseau, et lui seul, à joindre le port 5432 de l'hôte. Le trafic d'un
     conteneur vers l'hôte arrive par l'interface du pont du réseau compose (`br-<identifiant>`), classée par Docker
     dans une zone propre. Deux solutions :
     ```sh
     # (a) règle riche limitée au sous-réseau, dans la zone de l'interface du pont :
     zone=$(firewall-cmd --get-zone-of-interface=br-<identifiant>)     # identifiant : docker network inspect lexpage_default -f '{{.Id}}'
     firewall-cmd --permanent --zone="$zone" --add-rich-rule='rule family="ipv4" source address="172.30.249.0/24" port port="5432" protocol="tcp" accept'
     # (b) à défaut, classer l'interface du pont dans la zone « trusted » (tout le trafic du pont vers l'hôte est alors accepté) :
     firewall-cmd --permanent --zone=trusted --add-interface=br-<identifiant>
     firewall-cmd --reload
     ```
     Le nom `br-<identifiant>` dépend du réseau créé par `docker compose` : il n'existe qu'une fois ce réseau créé, et
     change s'il est recréé. **La sauvegarde de `deploy/update.sh` passe aussi par ce réseau** (service `pgtools`) : sans
     règle de pare-feu valide pour lui, elle échouerait et `update.sh` s'arrêterait avant toute modification. Il faut donc
     créer le réseau du compose **avant** le premier déploiement, puis y appliquer la règle :
     ```sh
     cd /srv/lexpage/repo/deploy && LEXPAGE_IMAGE=lexpage:unused docker compose -f compose.prod.yaml run --rm -T --no-deps pgtools true
     docker network inspect lexpage_default -f '{{.Id}}'          # les 12 premiers caractères donnent br-<identifiant>
     ```
     (le réseau persiste ensuite ; `docker compose down` le supprimerait : refaire alors cette étape). **Test de
     l'accès, avant le premier déploiement** (une fois la règle posée), avec le conteneur d'outils du compose :
     ```sh
     cd /srv/lexpage/repo/deploy && LEXPAGE_IMAGE=lexpage:unused docker compose -f compose.prod.yaml run --rm -T --no-deps \
       pgtools pg_isready -h host.docker.internal -p 5432
     ```
     (« accepting connections » : PostgreSQL est joignable par le réseau du compose ; l'authentification et `pg_hba.conf`
     sont ensuite contrôlés par `deploy/update.sh --dry-run` puis par la sauvegarde elle-même.)
     **À valider sur le serveur réel (et sur la VM de la section 1.5)** : le comportement de firewalld avec Docker varie
     selon les versions ; si la connexion échoue, regarder `firewall-cmd --list-all-zones` et `journalctl -u firewalld`.
   - rôle et base en UTF8 :
     ```sh
     sudo -u postgres /usr/pgsql-19/bin/psql
     ```
     ```sql
     CREATE ROLE lexpage LOGIN PASSWORD '<mot de passe>';
     CREATE DATABASE lexpage OWNER lexpage ENCODING 'UTF8' TEMPLATE template0;
     ```
   - contrôle : `SHOW server_version;`, `SELECT pg_encoding_to_char(encoding) FROM pg_database WHERE datname='lexpage';`,
     `SELECT left(rolpassword, 14) FROM pg_authid WHERE rolname='lexpage';` (doit afficher `SCRAM-SHA-256$`).
6. **SELinux (*enforcing* par défaut) et reverse proxy.** Trois points, **à valider sur le serveur réel** (et sur la VM
   de la section 1.5), car ils ne sont pas testables par la CI :
   1. **Montages de l'hôte dans les conteneurs** : `compose.prod.yaml` monte `static_pub`, `static_pub/images/avatars` et
      `media_pub` avec l'option **`:z`** : Docker les étiquette `container_file_t` (étiquette partagée), ce qui permet
      aux conteneurs d'y écrire malgré SELinux. Sans SELinux, `:z` est sans effet. Cela suppose que le démon Docker
      fonctionne avec le support SELinux (`docker info --format '{{.SecurityOptions}}'` doit contenir `name=selinux` ; sinon
      ajouter `"selinux-enabled": true` dans `/etc/docker/daemon.json` et redémarrer Docker ; le paquet `container-selinux`
      est installé avec Docker CE). **Ne jamais** utiliser `:z` ni `:Z` sur un répertoire système (`/home`, `/etc`...).
   2. **nginx doit pouvoir joindre gunicorn** : `setsebool -P httpd_can_network_connect 1` (nginx, contexte `httpd_t`,
      se connecte à `127.0.0.1:8000`).
   3. **nginx doit pouvoir LIRE les statiques et les avatars**, étiquetés `container_file_t` par `:z`, alors que
      `httpd_t` ne lit normalement que `httpd_sys_content_t` : sans action, nginx renvoie **403** sur `/static/` (refus
      AVC dans `/var/log/audit/audit.log`). Options, à choisir après essai :
      - **Module local (`audit2allow`)** : faire l'essai (le 403 produit les refus), puis
        ```sh
        ausearch -m avc -c nginx -ts recent | audit2allow -M lexpage-nginx   # relire lexpage-nginx.te : lecture de container_file_t seulement
        semodule -i lexpage-nginx.pp
        ```
        Relire le fichier `.te` avant de l'installer : il ne doit autoriser que la lecture des fichiers et répertoires
        `container_file_t` par `httpd_t`.
      - **Servir les statiques depuis un conteneur** nginx ou Caddy qui partage les mêmes volumes (avec `:z`) et qui
        reçoit HTTPS à la place du nginx de l'hôte ; plus de problème d'étiquette, mais un service de plus à ajouter au
        compose (non fourni dans ce dépôt).
      En cas de blocage, ne pas passer SELinux en *permissive* pour toute la machine : `semanage permissive -a httpd_t`
      limite le mode permissif à nginx, le temps de relever les refus (`ausearch -m avc -ts recent`).
7. **Reverse proxy et TLS** : nginx et Let's Encrypt, avec l'exemple de [DEPLOIEMENT.md](DEPLOIEMENT.md#reverse-proxy)
   (redirection HTTP vers HTTPS en 301, statiques, **avatars**, médias, proxy vers `127.0.0.1:8000`, et
   `proxy_set_header X-Forwarded-Proto $scheme;` : sans lui, les liens générés par l'application seraient en
   `http://`) :
   ```sh
   dnf install -y nginx && systemctl enable --now nginx
   # CentOS Stream / RHEL : certbot est dans EPEL ; Fedora : directement dans les dépôts.
   dnf install -y epel-release && dnf config-manager --set-enabled crb      # CentOS Stream / RHEL seulement
   dnf install -y certbot python3-certbot-nginx
   certbot --nginx -d www.example.org      # émission, ou restaurer /etc/letsencrypt depuis config.tgz
   ```
   Le **renouvellement** doit passer par une unité systemd, pas par cron : `systemctl enable --now certbot-renew.timer`
   (le nom et la présence de cette unité dépendent du paquet : vérifier avec `systemctl list-timers '*certbot*'` ; à
   défaut, créer un timer qui lance `certbot renew --deploy-hook "systemctl reload nginx"`). Tester :
   `certbot renew --dry-run`. Le pare-feu (point 2) doit laisser passer 80 et 443. Pour les points SELinux du reverse
   proxy, voir le point 6.
8. **Clone et répertoire de déploiement** :
   ```sh
   install -d -o deploy -g deploy /srv/lexpage
   sudo -u deploy git clone https://github.com/AlexandreDecan/lexpage.git /srv/lexpage/repo
   cd /srv/lexpage/repo && sudo -u deploy git checkout v4.4.0
   cd deploy
   install -d -o 10001 -g 10001 static_pub static_pub/images static_pub/images/avatars media_pub
   sudo -u deploy install -d -m 700 backups
   # lexpage.env (copié depuis le gestionnaire de secrets), droits 600 :
   sudo -u deploy install -m 600 /chemin/vers/lexpage.env lexpage.env
   ```
   `static_pub` et `media_pub` appartiennent à l'UID **10001** (utilisateur `appuser` de l'image). `static_pub/images/avatars`
   est monté dans le conteneur : c'est là que sont écrits les avatars envoyés. Les étiquettes SELinux sont posées par
   Docker au démarrage (`:z`), pas par `chcon`.

## 4. Restauration et premier déploiement

1. **Restaurer le dump** dans PostgreSQL 19 (le rôle propriétaire est `lexpage`, `--no-owner --role` y rattache les objets).
   Le schéma `public` et le `plpgsql` du dump existent déjà dans la base cible (le dump d'un PostgreSQL 9.6 contient
   `CREATE SCHEMA public`) et le commentaire de `plpgsql` échouerait sous `--role` : on les exclut de la restauration.
   ```sh
   install -d -o postgres -g postgres -m 700 /var/tmp/restore     # y copier lexpage.dump (propriétaire postgres)
   cd /var/tmp/restore
   PGBIN=/usr/pgsql-19/bin
   $PGBIN/pg_restore --list lexpage.dump | grep -v -E ' SCHEMA - public |EXTENSION - plpgsql|COMMENT - EXTENSION plpgsql' > restore.list
   sudo -u postgres $PGBIN/pg_restore -d lexpage --no-owner --no-acl --role=lexpage --exit-on-error -L restore.list lexpage.dump
   ```
   (`pg_restore` doit être de PostgreSQL 19 : les index sont reconstruits avec les règles de tri de la nouvelle
   distribution, ce qui évite tout souci de collation.) Contrôle : comparer quelques `SELECT count(*)` (utilisateurs,
   billets, messages du board) avec l'ancien serveur. La répétition a vérifié l'absence de perte pour toutes les tables.
   Supprimer `/var/tmp/restore` ensuite.
2. **Restaurer les fichiers** : avatars dans `static_pub/images/avatars/` (`tar xzf static_avatars.tgz --strip-components=3`
   adapté au chemin de l'archive, puis `chown -R 10001:10001 static_pub/images/avatars`), et `media_pub` si besoin.
   Les avatars déjà enregistrés par adresse `http://` seront réécrits en `https://` après le premier déploiement (étape 3 ci-dessous, commande `https_avatars`).
3. **Premier déploiement**, depuis le clone :
   ```sh
   cd /srv/lexpage/repo
   deploy/check.sh                # accès réseau à PostgreSQL : sauvegarde, sous-réseau, listen_addresses, ordre de démarrage
   deploy/update.sh --dry-run     # vérifications sans rien modifier
   deploy/update.sh               # sauvegarde, build, migrate, démarrage, smoke test
   ```
   **`deploy/check.sh` d'abord** : il teste en une fois la connexion de la sauvegarde (service `pgtools`, par le réseau du
   compose), le sous-réseau du compose, `listen_addresses`, et l'ordre de démarrage PostgreSQL après Docker (le test de
   l'application, lui, est ignoré tant qu'aucune image n'est construite : le relancer après le premier `update.sh`).
   À relancer à chaque fois que la sauvegarde ou `update.sh` échoue, et après tout redémarrage du serveur. Chaque ligne
   `[ÉCHEC]` indique la cause probable (`pg_hba.conf`, pare-feu, `listen_addresses`, mot de passe).
   Pas besoin de vider Redis : il est neuf. Le script affiche la durée de chaque migration. Vérifier ensuite
   `docker network inspect lexpage_default` : le sous-réseau doit être `172.30.249.0/24`.
   - **Avatars enregistrés en `http://`** : avant le passage à HTTPS, un avatar envoyé depuis le disque était enregistré
     avec une adresse `http://<domaine du site>/static/images/avatars/...`, ce que les navigateurs bloquent désormais
     (contenu mixte). **Une fois, après le premier déploiement**, les réécrire en `https://` (la commande est idempotente
     et ne touche pas aux avatars hébergés ailleurs ; les domaines sont `SITE_DOMAIN` et `DJANGO_ALLOWED_HOSTS`, plus
     d'éventuels `--domain ancien.example.org`) :
     ```sh
     cd /srv/lexpage/repo/deploy
     export LEXPAGE_IMAGE="$(cut -d' ' -f1 .current-image)"
     docker compose -f compose.prod.yaml run --rm -T --no-deps web python manage.py https_avatars --dry-run   # nombre et exemples
     docker compose -f compose.prod.yaml run --rm -T --no-deps web python manage.py https_avatars             # réécriture
     ```
     La répétition (`rehearse_migration.sh`) l'exécute sur des avatars `http://` générés.
   - ⚠️ Lors de ce **premier** déploiement, il n'y a **pas d'image précédente** : le retour automatique est sans effet.
     En cas d'échec, corriger la cause (`docker compose -f deploy/compose.prod.yaml logs web`) et relancer le script, ou
     restaurer le dump (section 7).
4. **Tâches planifiées** à recréer, avec des **timers systemd** (plus naturels que cron ici : journaux dans
   `journalctl`, exécution manuelle avec `systemctl start`). Elles lancent une commande de gestion dans l'image courante :
   - `send_by_mail` : e-mails de notifications en attente, **toutes les heures** (le code n'envoie qu'à 12 h) ;
   - `publish_next_post` : publication planifiée des billets, **toutes les heures** (le code tolère 10 minutes
     d'imprécision ; reprendre la fréquence de l'ancien crontab relevé en 1.2) ;
   - `clean` : suppression des inscriptions non activées et expirées, **une fois par jour**. La commande est
     **corrigée** dans cette PR (elle utilisait `NoArgsCommand`, supprimé de Django).

   Une unité modèle commune (`/etc/systemd/system/lexpage-task@.service`) :
   ```ini
   [Unit]
   Description=Lexpage : commande de gestion %i
   After=docker.service
   Requires=docker.service

   [Service]
   Type=oneshot
   User=deploy
   WorkingDirectory=/srv/lexpage/repo/deploy
   # $$ : échappement systemd du signe dollar ; .current-image est écrit par deploy/update.sh
   ExecStart=/bin/sh -c 'LEXPAGE_IMAGE=$$(cut -d" " -f1 .current-image) exec docker compose -f compose.prod.yaml run --rm -T --no-deps web python manage.py %i'
   ```
   et un timer par tâche (`/etc/systemd/system/lexpage-send_by_mail.timer`, `lexpage-publish_next_post.timer`,
   `lexpage-clean.timer`) :
   ```ini
   [Unit]
   Description=Lexpage : send_by_mail

   [Timer]
   # pour clean : OnCalendar=*-*-* 04:15:00
   OnCalendar=hourly
   Unit=lexpage-task@send_by_mail.service
   Persistent=true

   [Install]
   WantedBy=timers.target
   ```
   (pour les deux autres : `Unit=lexpage-task@publish_next_post.service` et `Unit=lexpage-task@clean.service`).
   Puis `systemctl daemon-reload && systemctl enable --now lexpage-send_by_mail.timer lexpage-publish_next_post.timer
   lexpage-clean.timer`. Test à la main : `systemctl start lexpage-task@clean.service && journalctl -u
   'lexpage-task@clean.service' -n 20`. Si l'on préfère cron, la ligne équivalente est
   `0 * * * * cd /srv/lexpage/repo/deploy && LEXPAGE_IMAGE=$(cut -d' ' -f1 .current-image) docker compose -f compose.prod.yaml run --rm -T --no-deps web python manage.py send_by_mail`
   (idem avec `clean` une fois par jour). Ajouter aussi le timer de sauvegarde quotidienne hors serveur
   ([DEPLOIEMENT.md](DEPLOIEMENT.md)).
5. **Basculer le DNS** (si l'adresse change), puis retirer la page de maintenance.

## 5. Vérifications post-déploiement

À cocher une à une, navigateur privé puis compte connecté :

- [ ] Connexion, **déconnexion (POST)**, inscription **avec reCAPTCHA** (nouvelles clés), réinitialisation de mot de
      passe (e-mail reçu) ;
- [ ] Minichat (envoi, `@mention`, notification), notifications, board (lecture, réponse, citation), blog (lecture,
      brouillon, proposition), messagerie privée, recherche ;
- [ ] Flatpages : édito, à propos, aide au balisage (BBCode, Markdown) ;
- [ ] Les **4 thèmes** (Lexpage, Nowel, Saint-Patrick, Halloween), choisis dans le profil, en parcourant : accueil,
      billet, liste des billets, board (discussion longue), profil, messagerie, formulaire d'inscription, page 404 ;
- [ ] **Avatars** : affichage des anciens (profil d'un ancien membre) et envoi d'un nouveau (le fichier apparaît dans
      `static_pub/images/avatars/` et s'affiche) ; l'adresse d'un avatar saisie en `http://` est refusée en production ;
- [ ] **Type MIME des avatars (`.upload`)** : envoyer successivement un avatar **jpg**, un **gif** et un **png** (chacun
      remplace le précédent, sous le même nom `<utilisateur>.upload`) : chacun s'affiche dans le profil, le board et le
      minichat. `curl -sI https://<site>/static/images/avatars/<utilisateur>.upload` renvoie `Content-Type: image/png`
      (ou le type choisi dans `default_type`, jamais `application/octet-stream`) et `X-Content-Type-Options: nosniff` ;
- [ ] **Avatars réécrits** : `manage.py https_avatars` lancé (section 4.3), puis seconde exécution à `0 avatar(s)` ;
- [ ] Flux RSS (`/posts/rss/`, `/board/rss/`), API REST (`/board/api/message/<id>/`, suggestions d'utilisateurs),
      embeds de liens via `noembed.com` (le navigateur contacte `https://noembed.com`), envoi d'e-mails ;
- [ ] Tâches planifiées : `systemctl list-timers 'lexpage-*'`, puis exécution manuelle de `send_by_mail`,
      `publish_next_post` et `clean` (section 4.4) ;
- [ ] **Console JS sans erreur** sur les pages principales (outils de développement) ;
- [ ] En-têtes : `X-Content-Type-Options: nosniff`, cookies `Secure`, `curl -sI https://<site>/static/css/style.<hash>.css`
      (cache longue durée) ; les statiques ont un nom haché ;
- [ ] `deploy/check.sh` sans `[ÉCHEC]` (connexion de la sauvegarde et de l'application, `listen_addresses`, ordre de
      démarrage), **après un redémarrage complet du serveur** aussi ;
- [ ] `docker compose -f deploy/compose.prod.yaml ps` (tout `healthy`), journaux sans erreur 500 ;
- [ ] **SELinux** : `ausearch -m avc -ts today` sans refus inattendu ; **firewalld** : `firewall-cmd --list-all` ne
      montre ni 5432 ni 8000 ouverts publiquement.

## 6. Effets pour les utilisateurs

- **Tout le monde doit se reconnecter une fois** : la `DJANGO_SECRET_KEY` est nouvelle, les sessions précédentes sont
  invalides.
- Les **liens de réinitialisation de mot de passe** émis avant la migration sont invalides.
- Les **hachages de mots de passe** sont mis à jour automatiquement à la connexion suivante (PBKDF2 passe de
  100 000 itérations, valeur par défaut de Django 2.0, à 1 000 000, valeur de Django 5.2 : la répétition le vérifie sur un
  compte de test).
- **Avatars** : en production, l'adresse d'un avatar doit commencer par `https://` (un avatar envoyé depuis le disque
  reçoit une adresse `https://`). Les avatars envoyés depuis le disque et enregistrés en `http://<domaine du site>` sont
  **réécrits en `https://`** par `manage.py https_avatars` (section 4.3, une fois après le premier déploiement). Les
  avatars **hébergés ailleurs** en `http://` ne sont pas touchés : ils restent stockés (le navigateur peut les bloquer,
  contenu mixte) et l'utilisateur qui **réédite son profil** devra passer l'adresse en `https://` (ou envoyer un fichier)
  pour pouvoir enregistrer le formulaire : le message d'erreur l'indique.
- Les **CSS et JS** sont rechargés par les navigateurs (noms de fichiers hachés).
- Les nouvelles pages d'erreur, de connexion et la déconnexion par formulaire POST (un lien GET vers la déconnexion ne
  fonctionne plus) sont visibles.

## 7. Retour arrière : « corriger et avancer »

**Une fois le disque effacé, l'ancien site ne peut plus être relancé** : il n'y a ni snapshot, ni ancienne application
conservée. Reconstituer l'ancienne pile (Python 3.6, Django 2.0, PostgreSQL 9.6) ailleurs à partir des sauvegardes n'est
pas préparé et n'est pas une option réaliste. Tout se joue donc **avant** l'effacement (répétition, sauvegardes
vérifiées, section 1.5 et 2) ; après, on **corrige et on avance** à partir des sauvegardes.

| Moment | Action | Durée |
| --- | --- | --- |
| **Avant la réinstallation** (sections 1 et 2) | Rien à défaire : retirer la page de maintenance et rallumer l'ancienne application. **C'est la dernière possibilité de revenir à l'ancien site.** | 5 min |
| **Réinstallation commencée ou terminée, avant la restauration** | Pas de retour. Poursuivre l'installation de la pile (section 3), qui a été répétée sur la VM. Si la distribution elle-même pose problème, la réinstaller (autre version ou autre distribution de la famille) en repartant de la section 3. | 1 à 4 h |
| **Restauration ou premier déploiement en échec** (migrations, démarrage, smoke test) | Pas d'image précédente. Lire les journaux, corriger, relancer `deploy/update.sh`. Si la base est partiellement migrée : supprimer et recréer la base `lexpage`, puis refaire la restauration du dump (section 4.1). | 15 à 60 min |
| **Défaut découvert après la mise en ligne** | Défaut mineur : correctif et nouveau tag (`deploy/update.sh`). Défaut bloquant : si les données sont saines, corriger et redéployer un tag corrigé (`deploy/update.sh --rollback` n'est utile qu'à partir de la seconde version déployée, et ne défait pas les migrations) ; si les données sont corrompues, restaurer le dump d'avant migration (`backups/` du serveur, ou le dump final hors serveur) et redéployer le tag corrigé. | 30 à 90 min |

**Critères de décision** (à valider avant la fenêtre) :

- *Avant d'effacer le serveur* (go / no-go) : sommes de contrôle vérifiées hors serveur, `pg_restore --list` lu, test de
  restauration réussi, répétition sur VM réussie. **Au moindre doute, on ne réinstalle pas** : on reporte la fenêtre,
  l'ancien site tourne toujours.
- *Après l'effacement* : on **avance toujours**. Si, deux heures après le début de la restauration, le site ne répond
  pas, ou si un défaut touche l'authentification, la perte de données ou l'écriture en base, on arrête les essais
  improvisés : on applique la ligne correspondante du tableau, en repartant de la répétition documentée (section 1.5).
- La **page de maintenance** reste en place tant que les vérifications de la section 5 ne sont pas terminées ; annoncer
  un horaire de reprise réaliste plutôt que de remettre en ligne un site à moitié vérifié.

## 8. Après la mise en production

- [ ] **Surveillance des erreurs 500 pendant 48 h** (e-mails aux `DJANGO_ADMINS`, `docker compose logs web`) ;
- [ ] **Montée progressive de `DJANGO_SECURE_HSTS_SECONDS`** : 300, puis 86400, puis 31536000, en relançant
      `deploy/update.sh` après chaque modification de `lexpage.env` (HSTS est difficile à annuler : ne passer au palier
      suivant qu'une fois HTTPS validé partout, sous-domaines compris) ;
- [ ] **Sauvegardes** : timer quotidien (`deploy/backup.sh --keep 14`, [DEPLOIEMENT.md](DEPLOIEMENT.md)) avec copie
      **hors serveur** ; rétention suggérée : 14 quotidiennes sur le serveur, 8 hebdomadaires et 12 mensuelles hors
      serveur ; **test de restauration trimestriel** (conteneur `postgres:19` jetable, voir la section 2) ; conserver les
      sauvegardes d'avant mise à jour tant que la version n'est pas stabilisée. **Conserver aussi les sauvegardes
      finales de l'ancien site** (dump, avatars, configuration) plusieurs mois ;
- [ ] **Occasionnellement** (tous les quelques mois) : `deploy/prune-static.sh --dry-run` puis `deploy/prune-static.sh`
      pour supprimer les anciens statiques hachés (copie additive de `static-sync`) ; `images/avatars/` n'est jamais
      touché ([DEPLOIEMENT.md](DEPLOIEMENT.md#nettoyer-les-anciens-statiques--deployprune-staticsh)) ;
- [ ] Supprimer les branches `update/etape-*` et `upgrade/*` (une fois la fusion faite) ;
- [ ] Lancer manuellement `audit.yml` et `rehearse-migration.yml` depuis *Actions > Run workflow* (possible seulement
      une fois ces workflows sur `master`) ;
- [ ] Supprimer l'ancien `settings_prod.py` et les anciennes archives de configuration du serveur (elles contiennent des
      secrets), après avoir vérifié qu'une copie chiffrée existe hors serveur.

## Annexe : ce que la répétition a vérifié (et ce qu'elle ne vérifie pas)

`rehearse-migration.yml` (ou `scripts/rehearse_migration.sh`) : ancien schéma de `master` (Python 3.6, Django 2.0) sur
PostgreSQL 9.6 avec plusieurs milliers d'utilisateurs, billets, sujets et messages de board, conversations, messages de
minichat, notifications et slogans (`generate_fake_data`) ; `pg_dump -Fc` 9.6 ; `pg_restore` dans PostgreSQL 19 et 17 ;
`deploy/update.sh` (sauvegarde par le service `pgtools` du compose, build, `migrate` via `host.docker.internal`,
démarrage, smoke test) ; **PostgreSQL configuré comme en production** (dans le réseau de l'hôte, `listen_addresses`
sur localhost et l'adresse du pont Docker, `pg_hba.conf` n'acceptant le rôle applicatif que depuis le sous-réseau fixe du
compose : une connexion depuis le pont par défaut est refusée, ce qui détecte toute sauvegarde ou commande lancée hors
du réseau du compose) ; `deploy/backup.sh` lancé seul (sans `LEXPAGE_IMAGE`, comme le timer) ; `deploy/check.sh` ;
`manage.py https_avatars` (dry-run, réécriture, idempotence, avatars externes intacts) ; `deploy/prune-static.sh`
(dry-run, suppression, `images/avatars/` intact) ; sous-réseau fixe du réseau compose ; comptages avant et après ;
encodage UTF8 ; SCRAM ; `migrate --check`,
`makemigrations --check` (réglages de build **et** `settings_production`, zéro différence), `check --deploy` ; second
passage idempotent ; smoke test HTTP complet (pages, RSS, API, statique haché, avatar, connexion, déconnexion POST).
Rapports : artefacts `rapport-repetition-pg19` et `rapport-repetition-pg17` du workflow.

**Non vérifié par la CI** : l'ordre de démarrage PostgreSQL après Docker (systemd) et les règles de pare-feu (la
répétition ne les simule que par `pg_hba.conf`), l'affichage réel des avatars `.upload` par nginx (type MIME), les
e-mails d'erreur 500 envoyés par SMTP (testés seulement avec le backend de test), vos vraies données (d'où les répétitions de 1.1 et 1.5), la distribution cible (`dnf`, PGDG,
Docker CE), **`firewalld` et SELinux** (le runner de CI n'est ni sous SELinux ni sous firewalld : l'option `:z` y est
sans effet), le reverse proxy et TLS, les e-mails sortants, reCAPTCHA, `noembed.com`, les vues qui exigent des données
réelles spécifiques, les 4 thèmes visuellement, et les durées sur le matériel réel.
