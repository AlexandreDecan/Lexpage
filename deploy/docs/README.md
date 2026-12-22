# Documentation de déploiement de Lexpage

Trois documents, chacun avec un rôle distinct. **Un sujet n'est décrit en détail qu'à un seul endroit** ; les autres
documents y renvoient au lieu de le répéter.

| Document | Rôle | Durée de vie |
| --- | --- | --- |
| [MISE_EN_PRODUCTION.md](MISE_EN_PRODUCTION.md) | **Runbook de la bascule** : de l'ancien serveur (Python 3.6, Django 2.0, PostgreSQL 9.6) à la nouvelle pile sur un serveur AlmaLinux 10 réinstallé. Préparation, sauvegardes finales, installation du système et de la pile, reprise des données, vérifications. | Sert une fois, puis reste comme archive. |
| [DEPLOIEMENT.md](DEPLOIEMENT.md) | **Référence d'exploitation** : architecture, PostgreSQL et son volume, mises à jour, retour arrière, sauvegardes et restaurations, tâches planifiées, variables, reverse proxy. | Permanent : c'est le document à jour après la bascule. |
| [PR_MODERNISATION.md](PR_MODERNISATION.md) | **Texte de la PR finale** `update/modernisation` → `master` : résumé des changements et renvois vers les deux documents ci-dessus. | Archive : PR fusionnée (le tag qu'elle mentionne est abandonné). |

En cas de doute, les **scripts** (`deploy/update.sh`, `backup.sh`, `check.sh`, `task.sh`) et `deploy/compose.prod.yaml`
font foi : la documentation décrit ce qu'ils font, pas l'inverse.

## Décisions établies

Ces points sont fixés. Tout texte qui les contredit (ancien plan, ancien prompt, ancienne PR) est périmé.

- **Serveur** : le serveur actuel est entièrement réinstallé sous **AlmaLinux 10** (SELinux *enforcing*, `firewalld`).
  Pas de snapshot : stratégie « corriger et avancer », avec sauvegardes vérifiées hors serveur et répétition sur VM.
- **Déploiement** : **manuel**, depuis un clone du dépôt sur le serveur : `git pull --ff-only` puis `deploy/update.sh`.
  Aucun déploiement automatique, aucun registre d'images, aucun secret GitHub.
- **Versions** : *rolling release*. `master` est la version déployée, **sans tag** ; le développement se fait toujours
  dans d'autres branches.
- **Application** : image Docker `prod` construite **sur le serveur** ; gunicorn dans le conteneur `web`, derrière
  **nginx sur l'hôte** (HTTPS, statiques, avatars).
- **PostgreSQL 19 tourne dans un conteneur** : service `db` de `compose.prod.yaml`, image `postgres:19`, la même qu'en
  développement et en CI. **Rien n'est installé sur l'hôte** pour PostgreSQL ; aucun port n'est publié.
- **Données PostgreSQL** : volume Docker **externe** `lexpage_pgdata`. `deploy/update.sh` le crée au premier
  déploiement ; `docker compose down -v` ne le supprime **pas** ; seul `docker volume rm lexpage_pgdata` le fait.
- **Redis 8** : conteneur `redis`, sans volume (simple cache, rien à sauvegarder).
- **Code et état séparés** : le clone (`/srv/lexpage/repo`, utilisateur `alexandre`) ne contient que du code et peut
  être recloné sans perte ; tout l'état est dans `/srv/lexpage/` (`server.env`, auquel renvoie le lien `deploy/.env`).
- **Avatars envoyés** : fichiers de l'hôte dans `/srv/lexpage/static_pub/images/avatars/` (et non `media_pub`), montés
  dans le conteneur `web` (répertoire de l'hôte, pas un volume Docker : `down -v` ne le touche pas). Ils ne sont **pas**
  dans le dump PostgreSQL : à sauvegarder à part.
- **Secrets** : `/srv/lexpage/lexpage.env` (droits 600, hors du clone). Nouvelle `DJANGO_SECRET_KEY` et nouvelles clés reCAPTCHA.
- **Tâches planifiées** : timers systemd versionnés dans `deploy/systemd/` (sauvegarde, `clean`, `send_by_mail`,
  `publish_next_post`).
- **Répétition de migration** (`rehearse-migration.yml`, `scripts/rehearse_migration.sh`) : utile jusqu'à la bascule,
  à supprimer une fois la production stabilisée (runbook, section 8).
