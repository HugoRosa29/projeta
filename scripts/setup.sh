set -x  # Habilita o debug do shell
setup_environment() {
    sleep 5  # Aguarda a propagação da nova tag

    # Prioriza a variável CI_COMMIT_TAG se ela estiver definida
    if [[ -n "$CI_COMMIT_TAG" ]]; then
        TAG_NAME="$CI_COMMIT_TAG"
    else
        TAG_NAME=$(curl --header "Authorization: Bearer $TOKEN_ACCESS" \
            "https://gitlab.terracap.df.gov.br/api/v4/projects/$CI_PROJECT_ID/repository/commits/$CI_COMMIT_SHA/refs?type=tag" |
            sed -n 's/.*"name":"\([^"]*\)".*/\1/p')
    fi

    BRANCH_NAME=$(curl --header "Authorization: Bearer $TOKEN_ACCESS" \
        "https://gitlab.terracap.df.gov.br/api/v4/projects/$CI_PROJECT_ID/repository/commits/$CI_COMMIT_SHA/refs?type=branch" |
        sed -n 's/.*"name":"\([^"]*\)".*/\1/p')

    # Verifica se a TAG_NAME foi corretamente atribuída
    echo "🔍 CI_COMMIT_TAG: $CI_COMMIT_TAG"
    echo "🔍 CI_COMMIT_SHA: $CI_COMMIT_SHA"
    echo "🔍 TAG_NAME Detectada: $TAG_NAME"
    echo "🔍 BRANCH_NAME Detectada: $BRANCH_NAME"

    if [[ -n "$TAG_NAME" ]]; then
        if [[ "$TAG_NAME" =~ ^h.*$ ]]; then
            AMBIENTE="homol"
            ENV_FILE="$HOMOL_ENV_FILE"
        elif [[ "$TAG_NAME" =~ ^v.*$ ]]; then
            AMBIENTE="prod"
            ENV_FILE="$PROD_ENV_FILE"
        elif [[ "$TAG_NAME" =~ ^devatual.*$ ]]; then
            AMBIENTE="devatual"
            ENV_FILE="$DEVATUAL_ENV_FILE"
        else
            AMBIENTE="develop"
            ENV_FILE=""
        fi
    else
        if [[ "$BRANCH_NAME" == "develop" ]]; then
            AMBIENTE="develop"
            ENV_FILE="$DEVDIF_ENV_FILE"
        else
            AMBIENTE="develop"
            ENV_FILE=""
        fi
    fi

    echo "🟢 Ambiente detectado: $AMBIENTE"
    export AMBIENTE
    export ENV_FILE

    # Verifica se o Dockerfile indicado por ARQUIVO_DOCKERFILE existe no projeto
    if [[ "$ARQUIVO_DOCKERFILE" == ".ci/Dockerfile" ]] && [[ ! -f ".ci/Dockerfile" ]]; then
        echo "⚠️ Caminho .ci/Dockerfile não encontrado. Usando ./Dockerfile como fallback."
        export ARQUIVO_DOCKERFILE="./Dockerfile"
        export DOCKER_BUILD_BASE="."
    fi
}
