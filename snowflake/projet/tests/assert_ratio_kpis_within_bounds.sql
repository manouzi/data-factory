-- Plausibilité des taux (part d'un tout) : valeur comprise entre 0 et 1. La marge opérationnelle, ratio
-- signé (négative un dimanche sans expédition), n'est pas un taux : elle est exclue.
-- Une valeur hors bornes n'est pas forcément une erreur de calcul (le taux de service daté par flux
-- dépasse 100 % quand des affectations d'une commande de la veille tombent après minuit) : c'est un
-- signal à expliquer avant de présenter le chiffre. « Réconcilié » ne veut pas dire « juste ».
-- severity: warn
-- owner: DATA
SELECT
  m.kpi_id,
  m.date_day,
  m.value
FROM {{ ref('mart_kpi_daily') }} AS m
JOIN {{ ref('kpi_catalog') }} AS c
  USING (kpi_id)
WHERE
  c.unit = 'ratio' AND m.kpi_id <> 'op_margin' AND (
    m.value < 0 OR m.value > 1
  )
