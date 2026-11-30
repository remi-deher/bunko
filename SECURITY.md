# Sécurité

Pour signaler une faille, n'ouvrez pas d'issue publique : utilisez « Report a vulnerability » dans l'onglet *Security* du dépôt (signalement privé).

Bunko protège l'interface par un mot de passe (`BUNKO_PASSWORD`, ou choisi dans l'assistant de premier lancement ; seule son empreinte scrypt est conservée, dans `data/.password-hash`). Tant qu'aucun mot de passe n'est choisi, la première personne qui ouvre l'interface peut le définir : terminez l'assistant avant d'exposer le port. Ne l'exposez pas sur Internet sans HTTPS (voir `BUNKO_COOKIE_SECURE` dans le README).

Seule la dernière version publiée reçoit des correctifs.
