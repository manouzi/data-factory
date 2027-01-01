{# Test générique : la condition doit être vraie pour chaque ligne. Renvoie les lignes fautives. #}
{% test expression(model, column_name, condition) %}
select * from {{ model }} where not ({{ condition }})
{% endtest %}
