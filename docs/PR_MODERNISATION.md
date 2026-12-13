# Texte prêt à coller pour la PR finale `update/modernisation` vers `master`

> Ce fichier contient le titre et la description de la PR finale (ne pas l'ouvrir avant que le mainteneur l'ait décidé).
> Les liens `#NNN` sont ceux du dépôt `AlexandreDecan/lexpage`.

**Titre** : Modernisation de Lexpage : Python 3.14, Django 5.2, PostgreSQL 19, frontend moderne, Docker et CI GitHub Actions (v4.4.0)

---

## Résumé

Cette PR amène `master` de Python 3.6 / Django 2.0 (serveur obsolète, dépendances de 2018 à 2020) à une pile actuelle,
testée en CI, déployable à la main depuis un clone du dépôt avec un seul script. Elle regroupe six étapes.

| Étape | PR | Contenu |
| --- | --- | --- |
| Préalable | #201 | Migration de la CI de Travis vers GitHub Actions (sur `master`). |
| 1 | #202 | Django 5.2 et Python 3.13 (paliers 2.2, 3.2, 4.2, 5.2), migrations vérifiées. |
| 2 | #203 | Dépendances Python verrouillées et modernisées (`pyproject.toml`, `uv.lock`). |
| 3 | #204 | Chaîne frontend : Dart Sass, npm, bibliothèques JS à jour (plus de Ruby, Compass ni Grunt). |
| 4 | #205 | Environnement de développement Docker, Ruff, pre-commit, documentation. |
| Externe | #206, #207 (commit `f7c8186`) | Dockerfile modernisé et mise à jour des dépendances, contribution de Julien Dessaux (adyxax). |
| 5 | #208 | CI/CD GitHub Actions, `settings_production` piloté par l'environnement, image Docker de production, Dependabot, CodeQL, audit hebdomadaire. |
| 6 | #209 | Préparation de la mise en production : répétition de migration, runbook, PostgreSQL 19, déploiement manuel `deploy/update.sh`, retrait du workflow de déploiement. |

L'étape 6 apporte notamment :

- `scripts/rehearse_migration.sh` et `.github/workflows/rehearse-migration.yml` : répétition complète de la migration
  (ancien schéma PostgreSQL 9.6 avec données volumineuses, `pg_dump` 9.6, `pg_restore` dans PostgreSQL 19 et 17,
  `deploy/update.sh`, smoke tests HTTP, rapport en artefact) ; commande `generate_fake_data` ;
- `docs/MISE_EN_PRODUCTION.md` (runbook de la réinstallation du serveur) et `docs/DEPLOIEMENT.md` (procédure courante) ;
- **déploiement manuel** : `deploy/update.sh` (vérifications, sauvegarde, build local, migrations, démarrage, smoke test,
  `--rollback`) et `deploy/backup.sh` ; **suppression de `deploy.yml`** (plus de job SSH, de publication GHCR,
  d'*environment* `production` ni de secrets `DEPLOY_*`) ;
- accès à PostgreSQL sur l'hôte depuis Docker (`host.docker.internal`), avatars persistants (`static_pub/images/avatars`) ;
- entrée de CI non bloquante PostgreSQL 19 ; retrait de Pillow (vulnérabilités connues, plus utilisé).

## Versions avant et après

| Composant | Avant (`master`) | Après |
| --- | --- | --- |
| Python | 3.6 | **3.14** |
| Django | 2.0.13 | **5.2.x** (LTS) |
| PostgreSQL (production) | 9.6 | **19** (17 testé aussi) |
| Serveur d'application | gunicorn 19.9 | gunicorn 23 (dans une image Docker `python:3.14-slim-trixie`) |
| Pilote PostgreSQL | psycopg2 2.7 | psycopg 3.3 |
| Cache | `django-redis-cache` 1.8, Redis (client 2.x) | backend Redis natif de Django, client redis 5.3, Redis 7 (Docker) |
| Django REST framework | 3.11 | 3.18 |
| django-recaptcha | 1.5 | 4.1 |
| django-widget-tweaks | 1.4.5 | 1.6 |
| Markdown | 2.6.11 | 3.11 |
| Minification | jsmin, csscompressor | rjsmin, rcssmin |
| Tests | selenium 3.9, coverage 4.5, coveralls | selenium 4.55, coverage 7.18, Ruff 0.14 (lint et format) |
| Gestion des dépendances | `requirements_*.txt` | `pyproject.toml` + `uv.lock` (uv) |
| Node.js | 16 (CI uniquement, pour Grunt) | **26** |
| Build CSS | Ruby 2.7 + Compass 1.0 + Sass 3.4 + Grunt | Dart Sass 1.79 + Autoprefixer + scripts npm |
| Nunjucks | 3.0.1 | 3.2.4 |
| jQuery | 2.1.4 | 3.7.1 |
| Bootstrap | 3.3.5 | bootstrap-sass 3.4.3 |
| Moment.js | 2.11 | 2.31 |
| Font Awesome | 4.x ancien | 4.7.0 |
| lodash | version vendored ancienne | 4.18 |
| Système (image) | Debian bullseye (CI) | Debian trixie |
| CI | Travis puis GitHub Actions (Python 3.6) | GitHub Actions : lint, frontend, tests (3.14 / 5.2, expérimentaux 3.15, Django 6, PostgreSQL 19), Selenium, image Docker, CodeQL, audit, répétition de migration |
| Déploiement | script manuel sur un serveur obsolète | image Docker construite sur le serveur par `deploy/update.sh`, sans déploiement automatique |

## Changements visibles pour les utilisateurs

- **Déconnexion par formulaire POST** (un lien direct vers la déconnexion ne fonctionne plus, c'est voulu par Django).
- **Sessions** : conservées seulement si l'ancien `SECRET_KEY` est réutilisé ; sinon tout le monde doit se reconnecter.
- **Liens de réinitialisation de mot de passe** émis avant la migration : invalides.
- **Mots de passe** : hachages mis à jour automatiquement à la connexion suivante (rien à faire).
- **CSS et JS** rechargés par les navigateurs (noms de fichiers hachés) ; jQuery, Bootstrap et Moment mis à jour.
- Thèmes, minichat, board, blog, messagerie : mêmes fonctionnalités, sur la nouvelle pile.
- Les avatars déjà envoyés sont conservés si `static_pub/images/avatars` est restauré (voir le runbook).

## Actions manuelles obligatoires

1. **Réinstaller le serveur** : snapshot du disque si possible, sauvegardes **hors serveur**, inventaire et sauvegarde des
   **autres services** hébergés (leur migration est hors périmètre). Voir `docs/MISE_EN_PRODUCTION.md`.
2. **Répéter la migration sur un dump réel** : `scripts/rehearse_migration.sh --dump prod.dump`.
3. **Préparer `lexpage.env`** depuis l'ancien `settings_prod.py` (table de correspondance du runbook) : conserver ou non
   `SECRET_KEY`, **vérifier les clés reCAPTCHA v2**, reprendre le SMTP, définir `DJANGO_CSRF_TRUSTED_ORIGINS`.
4. **Installer PostgreSQL 19** sur l'hôte : `listen_addresses` avec le pont Docker, `pg_hba.conf` en `scram-sha-256`
   limité au sous-réseau Docker, base en UTF8.
5. **Restaurer** : `pg_restore` du dump, avatars dans `static_pub/images/avatars/`, puis premier déploiement.
6. **Recréer les tâches planifiées** (`send_by_mail`, `publish_next_post`, etc.) ; la commande `clean` est cassée sur
   Django 5.2 (`NoArgsCommand`) et doit être corrigée avant d'être planifiée.
7. **Après la fusion** : créer le tag **`v4.4.0`**, restreindre la création des tags `v*`, lancer `audit.yml` et
   `rehearse-migration.yml` à la main (possible seulement une fois sur `master`), mettre à jour les protections de branche.
8. Mettre en place la **sauvegarde quotidienne hors serveur** (timer systemd, voir `docs/DEPLOIEMENT.md`) et augmenter
   `DJANGO_SECURE_HSTS_SECONDS` progressivement.

Plus aucun secret ni *environment* GitHub n'est nécessaire (le déploiement n'est plus automatisé).

## Ordre recommandé

1. Fusionner la PR de l'étape 6 dans `update/modernisation`, puis relire une dernière fois la CI et le rapport de
   répétition (artefacts `rapport-repetition-pg19` et `rapport-repetition-pg17`).
2. Répétition sur dump réel (runbook, section 1.1) ; préparation, snapshot et sauvegardes (sections 1 et 2).
3. **Fusionner cette PR** (`update/modernisation` vers `master`) ; vérifier que `ci.yml` est vert sur `master`.
4. **Créer le tag `v4.4.0`** sur le commit de fusion (aucun workflow ne s'y déclenche).
5. Pendant la fenêtre de maintenance, sur le serveur : `git clone`, `git checkout v4.4.0`, restauration, puis
   `deploy/update.sh` (sections 3 et 4 du runbook).
6. Vérifications post-déploiement, surveillance pendant 48 h, nettoyage (sections 5 à 8).

Runbook complet : [`docs/MISE_EN_PRODUCTION.md`](MISE_EN_PRODUCTION.md). Procédure courante :
[`docs/DEPLOIEMENT.md`](DEPLOIEMENT.md).

## Points de vigilance

- Le **retour arrière** vers l'ancienne application n'existe pas une fois le serveur réinstallé : snapshot et sauvegardes
  hors serveur sont indispensables.
- PostgreSQL 19 est très récent : la répétition et l'entrée de CI non bloquante sont les seules validations à ce jour.
- `deploy/update.sh --rollback` ne défait pas les migrations ; au premier déploiement il n'y a pas d'image précédente.
- La commande de gestion `clean` utilise une API de Django supprimée (`NoArgsCommand`) : elle échoue sur Django 5.2.
- Les avatars sont écrits dans `static_pub/images/avatars` (et non dans `media_pub`) : ce répertoire doit être restauré
  et appartenir à l'UID 10001.
- `makemigrations --check` avec `settings_production` signale `profile.0003_alter_profile_avatar` : le validateur d'URL
  de `Profile.avatar` dépend de `SITE_SCHEME` (`https` en production). Sans effet sur la base ; le contrôle de la CI
  (`settings_dev`) est vert. À corriger un jour dans le modèle.
