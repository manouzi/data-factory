opts = ["A · Usine à technologies","B · Monolithe pédagogique","C · Noyau + couches + expériences","D · Compilateur d'entreprises","C+ · Recommandation A5"]
crit = ["Valeur pédagogique","Réalisme","Maîtrise du coût de maintenance","Maîtrise de la complexité","Performance sur cette machine","Extensibilité","Facilité d'utilisation","Valeur professionnelle"]
M = [  # lignes = critères, colonnes = options (1..5)
 [2,3,4,4,5],
 [3,2,4,2,4],
 [1,5,4,2,4],
 [1,5,4,2,3],
 [2,4,4,4,4],
 [4,2,4,5,5],
 [1,5,4,3,4],
 [3,2,4,3,5],
]
SUB=[("usine à","technologies"),("monolithe","pédagogique"),("noyau + couches","+ expériences"),("compilateur","d’entreprises"),("recommandation","A5")]
col = {1:"#b5542c",2:"#d9956f",3:"#c9c2b4",4:"#7fa7bd",5:"#2d6a8a"}
x0,y0,cw,ch=250,70,104,40
out=[f'<svg class="fig-matrice" viewBox="0 0 {x0+cw*5+20} {y0+ch*8+100}" role="img" aria-labelledby="mx-t mx-d">',
'<title id="mx-t">Matrice de comparaison des cinq options d\'architecture</title>',
'<desc id="mx-d">Pour chaque critère, un niveau de 1 (défavorable) à 5 (favorable) par option ; le raisonnement de chaque cellule figure dans le tableau qui suit. Aucun total n\'est calculé.</desc>']
for j,o in enumerate(opts):
    a,b=o.split(" · ")
    out.append(f'<text class="mx-opt" x="{x0+cw*j+cw/2}" y="{y0-42}" text-anchor="middle">{a}</text>')
    l1,l2=SUB[j]
    out.append(f'<text class="mx-sub" x="{x0+cw*j+cw/2}" y="{y0-22}" text-anchor="middle">{l1}</text>')
    out.append(f'<text class="mx-sub" x="{x0+cw*j+cw/2}" y="{y0-9}" text-anchor="middle">{l2}</text>')
for i,c in enumerate(crit):
    out.append(f'<text class="mx-crit" x="{x0-12}" y="{y0+ch*i+ch/2+5}" text-anchor="end">{c}</text>')
    for j in range(5):
        v=M[i][j]
        out.append(f'<rect x="{x0+cw*j+3}" y="{y0+ch*i+3}" width="{cw-6}" height="{ch-6}" rx="4" fill="{col[v]}"><title>{crit[i]} — {opts[j]} : {v}/5</title></rect>')
        out.append(f'<text class="mx-val{" mx-clair" if v in (1,5,4) else ""}" x="{x0+cw*j+cw/2}" y="{y0+ch*i+ch/2+5}" text-anchor="middle">{v}</text>')
# cadre option retenue C+ et C
out.append(f'<rect x="{x0+cw*2}" y="{y0-60}" width="{cw}" height="{ch*8+66}" fill="none" stroke="currentColor" stroke-dasharray="4 3" rx="6"/>')
out.append(f'<rect x="{x0+cw*4}" y="{y0-60}" width="{cw}" height="{ch*8+66}" fill="none" stroke="#2d6a8a" stroke-width="2.5" rx="6"/>')
ly=y0+ch*8+28
labels={1:"défavorable",3:"moyen",5:"favorable"}
for k in range(1,6):
    out.append(f'<rect x="{x0+ (k-1)*105}" y="{ly}" width="26" height="16" rx="3" fill="{col[k]}"/><text class="mx-leg" x="{x0+(k-1)*105+32}" y="{ly+13}">{k}{" "+labels[k] if k in labels else ""}</text>')
out.append(f'<text class="mx-leg" x="{x0}" y="{ly+42}">pointillé : option du Lead · trait plein : recommandation</text>')
out.append('</svg>')
open('/tmp/claude-1000/s/990830436576/scratchpad/matrice.svg','w').write("\n".join(out))
