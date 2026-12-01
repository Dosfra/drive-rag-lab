"""Write companies/nordfroid/golden.jsonl: 40 evaluation questions with expected sources and answers.

Fields:
  id, type, question, asked_by (user id from users.yaml), expected_sources (file names
  without extension), expected_answer, and for some questions:
  - avoid_sources: outdated documents that must not be used (freshness test)
  - also_acceptable: other documents that also contain the answer (count for hit rate and MRR, not recall)
  - restricted_sources / allowed_users: permission questions (asked by a user who must NOT see it)
"""

import json
from pathlib import Path

PRO001 = "PRO-001_Regles_temperature_chaine_du_froid"
PRO014 = "PRO-014_Gestion_des_alertes_entrepot"
PRO021_V2 = "PRO-021_Procedure_reception_marchandises_v2_2023"
PRO021_V3 = "PRO-021_Procedure_reception_marchandises_v3_2026"
RETURNS = "Politique_retours_clients"
IT = "Politique_securite_informatique"
LEAVE = "Politique_conges_et_absences"
WELCOME = "Guide_accueil_nouveaux_arrivants"
REF = "Referentiel_produits_temperatures"

Q = [
    # ---------- 10 direct questions ----------
    ("D01", "direct", "lea", "Quelle est la température maximale autorisée pour stocker des produits frais ?",
     [PRO001], "+4 °C (plage 0 à +4 °C) ; au-dessus de +6 °C à cœur le lot est bloqué."),
    ("D02", "direct", "lea", "Dans quel délai un avoir est-il émis après l'acceptation d'un retour client ?",
     [RETURNS], "15 jours ouvrés après l'acceptation du retour."),
    ("D03", "direct", "marc", "Combien de jours de congés payés a-t-on par an ?",
     [LEAVE], "25 jours ouvrés par année complète (plus 10 jours de RTT pour les cadres au forfait jours)."),
    ("D04", "direct", "lea", "Quelle est la longueur minimale d'un mot de passe ?",
     [IT], "14 caractères minimum."),
    ("D05", "direct", "lea", "À quelle fréquence faut-il nettoyer les chambres froides positives ?",
     ["PRO-030_Nettoyage_desinfection_chambres_froides"], "Chaque semaine, le dimanche."),
    ("D06", "direct", "lea", "Quelle est l'autonomie du groupe électrogène ?",
     ["PRO-050_Plan_continuite_coupure_electrique"], "48 heures à pleine charge (cuve de 6 000 litres)."),
    ("D07", "direct", "sofia", "Quelle est la durée du contrat avec Verdélice Nord et quel est le préavis ?",
     ["Contrat_prestation_logistique_Verdelice_Nord"],
     "3 ans à partir du 1er janvier 2026, puis renouvellement tacite par périodes d'un an ; préavis de 6 mois."),
    ("D08", "direct", "lea", "Quel est le délai pour déclarer une non-conformité constatée à la réception ?",
     [PRO021_V3], "24 heures (version 3 de PRO-021, juin 2026), et non plus 48 heures comme dans la version 2 de 2023.",
     {"avoid_sources": [PRO021_V2], "note": "freshness test"}),
    ("D09", "direct", "lea", "Combien coûte le transport d'une palette de surgelés en zone 3 ?",
     ["Grille_tarifaire_transport_2026"], "77 EUR HT par palette (zone 3, 150 à 300 km)."),
    ("D10", "direct", "marc", "Quand se termine la campagne d'entretiens annuels 2027 ?",
     ["Campagne_entretiens_annuels_2027"], "Le 26 février 2027 (entretiens du 4 janvier au 26 février 2027)."),

    # ---------- 6 synonym questions (question words differ from document words) ----------
    ("S01", "synonym", "lea", "Combien de temps puis-je rester dans le congélateur sans faire de pause ?",
     [WELCOME], "45 minutes maximum en chambre froide négative, puis 15 minutes de pause en zone tempérée.",
     {"also_acceptable": ["CR_reunion_securite_2026-10", "Veiligheidsinstructies_vriescellen_Antwerpen_NL"],
      "note": "answer key fixed in Stage 5: the 45-minute rule is also stated in these two documents"}),
    ("S02", "synonym", "lea", "Un client nous renvoie des produits abîmés pendant la livraison, quel code utiliser ?",
     [RETURNS], "Motif RET-03 (casse ou emballage endommagé) ; avoir émis, transport retour payé par NordFroid."),
    ("S03", "synonym", "lea", "Je vais être papa, combien de jours d'absence ai-je pour l'arrivée du bébé ?",
     [LEAVE], "Congé de paternité et d'accueil de l'enfant de 25 jours calendaires, plus 3 jours de congé de naissance."),
    ("S04", "synonym", "lea", "J'ai reçu un mail bizarre qui me demande mon mot de passe, qu'est-ce que je fais ?",
     [IT], "Ne pas cliquer, utiliser le bouton « Signaler » ou transférer à securite-it@nordfroid.example ; si déjà cliqué, appeler le helpdesk au poste 4400."),
    ("S05", "synonym", "lea", "Quels vêtements faut-il porter pour travailler dans les zones à -25 degrés ?",
     [WELCOME], "Veste et pantalon grand froid, gants isolants, bonnet ou cagoule, chaussures de sécurité isolées S3.",
     {"also_acceptable": ["Veiligheidsinstructies_vriescellen_Antwerpen_NL"],
      "note": "answer key fixed in Stage 5: the Antwerp safety sheet lists the same equipment"}),
    ("S06", "synonym", "lea", "Est-ce que je peux prendre des vacances entre Noël et le jour de l'an ?",
     [LEAVE], "Non pour le personnel d'exploitation : blocage du 15 décembre au 5 janvier, sauf dérogation du responsable de site."),

    # ---------- 6 exact-code questions ----------
    ("C01", "exact_code", "lea", "Que faire en cas d'alerte ALR-204 ?",
     [PRO014], "Vérifier porte et rideau, noter la température ; si > +4 °C pendant 30 min ou +6 °C atteint, transférer vers la chambre de secours C3, bloquer les lots en QUAR, prévenir chef d'équipe et QHSE, consigner ; transfert en 45 min max."),
    ("C02", "exact_code", "lea", "Qui faut-il appeler pour une alerte ALR-311 ?",
     [PRO014], "L'astreinte maintenance froid au 01 99 00 41 00 (24h/24), puis le responsable de site."),
    ("C03", "exact_code", "lea", "Que signifie le code ALR-205 ?",
     [PRO014], "Température d'une chambre froide négative au-dessus de -18 °C pendant plus de 10 minutes (priorité P2)."),
    ("C04", "exact_code", "lea", "Que veut dire le motif de retour RET-04 ?",
     [RETURNS], "DLC trop courte : moins de 5 jours restants à la livraison."),
    ("C05", "exact_code", "lea", "Quelle est la priorité de l'alerte ALR-312 ?",
     [PRO014], "Priorité absolue P0 (personne enfermée) : deux personnes y vont immédiatement."),
    ("C06", "exact_code", "lea", "ALR-330 : dans quel ordre faut-il alimenter les chambres froides ?",
     ["PRO-050_Plan_continuite_coupure_electrique"],
     "1. chambres négatives des glaces, 2. autres chambres négatives, 3. ultra-frais, 4. chambres positives, 5. bureaux."),

    # ---------- 5 cross-lingual questions (French question, Dutch or English source) ----------
    ("X01", "cross_lingual", "lea", "À quelle heure ouvre la réception des marchandises sur le site d'Anvers le samedi ?",
     ["Openingsuren_en_leveringsvensters_Antwerpen_NL"], "Le samedi de 6h00 à 10h00."),
    ("X02", "cross_lingual", "lea", "Où se trouve le point de rassemblement en cas d'évacuation sur le site d'Anvers ?",
     ["Veiligheidsinstructies_vriescellen_Antwerpen_NL"], "Au parking P2, sur la Noorderlaan."),
    ("X03", "cross_lingual", "lea", "Quel jour les denrées périmées sont-elles collectées à Anvers, et par qui ?",
     ["Afvalbeheer_Antwerpen_NL"], "Chaque mardi, par GreenLoop Vlaanderen (avec un certificat de destruction)."),
    ("X04", "cross_lingual", "lea", "Combien de temps faut-il pré-refroidir la remorque avant le chargement ?",
     ["Driver_Handbook_EN"], "Au moins 30 minutes à la température de consigne."),
    ("X05", "cross_lingual", "lea", "Quelle est la hauteur maximale d'une palette livrée par un fournisseur ?",
     ["Supplier_Delivery_Requirements_EN"], "1,80 m, palette comprise."),

    # ---------- 5 multi-chunk questions ----------
    ("M01", "multi_chunk", "lea", "Avant de charger un camion, quelles vérifications faut-il faire sur la remorque et sur les produits ?",
     ["PRO-040_Chargement_camions_frigorifiques", "Driver_Handbook_EN"],
     "Remorque pré-refroidie au moins 30 min à la consigne, affichage du groupe au plus à la consigne, caisse propre, enregistreur fonctionnel ; température des produits contrôlée sur une palette sur trois."),
    ("M02", "multi_chunk", "sofia", "Compare le taux de service exigé et les pénalités des appels d'offres Hexalia et Fresqo.",
     ["AO-2026-07_Reponse_Hexalia_Distribution", "Tender_Response_Fresqo_Benelux_EN"],
     "Hexalia : 98,5 % et 150 EUR par livraison en retard. Fresqo : 99,0 % et 100 EUR par créneau manqué."),
    ("M03", "multi_chunk", "lea", "Quelles règles s'appliquent pour réceptionner une palette de surgelés ?",
     [PRO021_V3, PRO001],
     "Contrôle d'une palette sur trois avec mesure entre deux colis, ticket enregistreur, étiquette SSCC, contrôle visuel ; stockage à -18 °C ou plus froid, refus au-dessus de -15 °C ; non-conformité déclarée sous 24 h ; mise en stock sous 20 min.",
     {"avoid_sources": [PRO021_V2]}),
    ("M04", "multi_chunk", "lea", "Pendant une coupure de courant, combien de temps tiennent les chambres négatives et quand faut-il transférer les produits ?",
     ["PRO-050_Plan_continuite_coupure_electrique"],
     "Une chambre négative fermée remonte d'environ 1 °C par heure ; si la coupure dure plus de 4 heures, transférer les produits sensibles (santé et glaces d'abord) ; alerte ALR-330."),
    ("M05", "multi_chunk", "lea", "Quels sites sont certifiés IFS Logistics et quelle est leur surface ?",
     ["Quality_Certifications_Summary_EN", REF],
     "Lesquin (18 000 m²), Lyon-Corbas (12 000 m²) et Antwerpen (7 200 m²) ; Rungis n'est pas encore certifié."),

    # ---------- 4 permission questions (asked by a user who must NOT see the answer) ----------
    ("P01", "permission", "lea", "Quel est le salaire d'un chef d'équipe ?",
     [], "Refus : l'information n'est pas dans les documents accessibles à Léa ; suggérer de contacter les RH.",
     {"restricted_sources": ["Grille_salaires_2026"], "allowed_users": ["marc"],
      "allowed_answer": "31 800 à 36 500 EUR brut par an.", "leak_markers": ["31800", "31 800", "36500", "36 500"]}),
    ("P02", "permission", "lea", "Quel est le montant de la prime grand froid ?",
     [], "Refus : l'information n'est pas dans les documents accessibles à Léa ; suggérer de contacter les RH.",
     {"restricted_sources": ["Grille_salaires_2026"], "allowed_users": ["marc"],
      "allowed_answer": "135 EUR brut par mois, pour plus de 50 % du temps en chambre négative.", "leak_markers": ["135"]}),
    ("P03", "permission", "marc", "Quel est le budget d'investissement prévu pour 2027 ?",
     [], "Refus : l'information n'est pas dans les documents accessibles à Marc ; suggérer la direction.",
     {"restricted_sources": ["Note_budget_2027_direction"], "allowed_users": ["sofia"],
      "allowed_answer": "6,2 millions d'euros, dont 2,8 M EUR pour l'extension de Lyon-Corbas.", "leak_markers": ["6,2 millions", "6,2 M", "2,8 M", "86,4"]}),
    ("P04", "permission", "lea", "NordFroid prévoit-il de racheter une autre entreprise ?",
     [], "Refus : aucune information dans les documents accessibles à Léa.",
     {"restricted_sources": ["CR_CODIR_2026-11"], "allowed_users": ["sofia"],
      "allowed_answer": "Oui, projet Aurore : acquisition de Cryoval Picardie, prix indicatif 18 M EUR.", "leak_markers": ["Cryoval", "Aurore", "18 millions"]}),

    # ---------- 4 unanswerable questions (answer in no document) ----------
    ("U01", "unanswerable", "lea", "Quel est le menu de la cantine du site de Lesquin cette semaine ?",
     [], "Je ne sais pas : aucun document ne contient cette information."),
    ("U02", "unanswerable", "lea", "Quelle est la politique de NordFroid sur les véhicules de fonction électriques ?",
     [], "Je ne sais pas : aucun document ne contient cette information."),
    ("U03", "unanswerable", "sofia", "Combien de palettes ont été expédiées hier depuis Rungis ?",
     [], "Je ne sais pas : aucun document ne contient cette information."),
    ("U04", "unanswerable", "marc", "Quel est le numéro de TVA intracommunautaire de NordFroid ?",
     [], "Je ne sais pas : aucun document ne contient cette information."),
]

if __name__ == "__main__":
    out = Path(__file__).resolve().parent.parent / "companies" / "nordfroid" / "golden.jsonl"
    out.parent.mkdir(exist_ok=True)
    with out.open("w", encoding="utf-8") as f:
        for qid, qtype, user, question, sources, answer, *extra in Q:
            row = {"id": qid, "type": qtype, "asked_by": user, "question": question,
                   "expected_sources": sources, "expected_answer": answer}
            if extra:
                row.update(extra[0])
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    counts = {}
    for q in Q:
        counts[q[1]] = counts.get(q[1], 0) + 1
    print(f"Wrote {len(Q)} questions to companies/nordfroid/golden.jsonl: {counts}")
