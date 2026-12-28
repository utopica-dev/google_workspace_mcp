#!/usr/bin/env bash
# Se corre cuando upstream/main no se puede mezclar solo. Deja en una rama todo
# lo que entra limpio (hasta el commit anterior al primer choque), intenta abrir
# el PR en ESTE repo y escribe el aviso. Nunca toca main. Siempre termina en rojo.
set -euo pipefail

repo="${GITHUB_REPOSITORY:?}"
resumen="${GITHUB_STEP_SUMMARY:-/dev/stdout}"
base=$(git rev-parse HEAD)

# Archivos que chocan de verdad (uv.lock se regenera; los workflows son del fork).
choques() {
  local salida
  if salida=$(git merge-tree --write-tree --name-only --no-messages "$base" "$1"); then
    return 0
  fi
  echo "$salida" | tail -n +2 | grep -v -e '^uv\.lock$' -e '^\.github/workflows/' || true
}

limpio=""
primero=""
for c in $(git rev-list --reverse --first-parent "$base..upstream/main"); do
  if [ -n "$(choques "$c")" ]; then primero="$c"; break; fi
  limpio="$c"
done

archivos=$(choques upstream/main)
atraso=$(git rev-list --count "$base..upstream/main")

pr=""
rama=""
nota="Ningun cambio entra limpio antes del primer choque: no se creo rama."
if [ -n "$limpio" ]; then
  rama="sync-upstream-$(git rev-parse --short "$limpio")"
  entran=$(git rev-list --count "$base..$limpio")
  if git ls-remote --exit-code --heads origin "$rama" >/dev/null 2>&1; then
    # Ya existe: no se pisa, puede tener arreglos hechos a mano.
    nota="La rama $rama ya existia con $entran commits que entran limpios; no se toco."
  else
    git checkout -q -b "$rama" "$base"
    if ! git merge --no-edit -m "merge: upstream hasta antes del primer choque" "$limpio"; then
      # Solo pueden quedar uv.lock y workflows en conflicto.
      for f in $(git diff --name-only --diff-filter=U | grep '^\.github/workflows/' || true); do
        git checkout --ours -- "$f" 2>/dev/null || git rm -qf -- "$f"
        git add -A -- "$f"
      done
      if git diff --name-only --diff-filter=U | grep -qx 'uv.lock'; then
        rm -f uv.lock && uv lock && git add uv.lock
      fi
      git commit --no-edit
    fi
    git rm -rq --ignore-unmatch -r .github/workflows
    git checkout "$base" -- .github/workflows
    git diff --cached --quiet || git commit --amend --no-edit
    if git push origin "$rama"; then
      nota="Rama $rama: $entran de $atraso commits entran limpios."
    else
      nota="No se pudo subir la rama $rama (ver el registro de este paso)."
      rama=""
    fi
    git checkout -q "$base"
  fi
fi

cuerpo=$(cat <<TXT
La sincronizacion con upstream se detuvo: hay choque y main no se modifico.

- Atraso: $atraso commits.
- $nota
- Primer commit que choca: ${primero:+$(git log -1 --format='%h %s' "$primero")}
- Archivos en choque contra upstream/main:
$(echo "$archivos" | sed 's/^/  - /')

Para terminar:
    git fetch https://github.com/taylorwilsdon/google_workspace_mcp main
    git checkout -b integracion origin/main && git merge FETCH_HEAD
Resolver los archivos listados conservando los parches locales (ver el inicio de
.github/workflows/sync-upstream.yml) y los workflows del fork.
TXT
)

if [ -n "$rama" ]; then
  # API REST contra este repo de forma explicita: gh pr create, con un remoto
  # llamado upstream, intentaba abrir el PR en el proyecto original.
  pr=$(gh api "repos/$repo/pulls?state=open&head=${repo%%/*}:$rama" --jq '.[0].html_url // empty') || pr=""
  if [ -z "$pr" ]; then
    if ! pr=$(gh api "repos/$repo/pulls" -f title="Sync upstream con choque: revisar a mano" \
        -f head="$rama" -f base=main -f body="$cuerpo" --jq .html_url); then
      echo "::warning::No se pudo abrir el PR. Si el error dice que Actions no puede crear PR, activar en Settings > Actions > General > Workflow permissions la casilla 'Allow GitHub Actions to create and approve pull requests'."
      pr="(sin PR; abrirlo desde https://github.com/$repo/compare/main...$rama?expand=1 )"
    fi
  fi
fi

{ echo "## Sincronizacion con upstream: requiere revision"; echo; echo "$cuerpo"; echo; echo "PR: ${pr:-ninguno}"; } >> "$resumen"
echo "::error::Choque con upstream en: $(echo "$archivos" | paste -sd, -). Atraso: $atraso commits. ${pr:-Sin PR.} Detalle en el resumen de la corrida."
exit 1
