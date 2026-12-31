#!/usr/bin/env bash
set -e

[[ -z "$VIRTUAL_ENV" ]] && echo "Refusing to run outside of venv. See README.md." && exit 100

python3 -m pip install 'fonttools[repacker] >= 4.41.1'

source url.sh
source helper.sh
source categories.sh

mkdir -p cache/

# Map each static font in categories.sh to its variable upstream.
declare -A vf_sources=(
    ["NotoSerifTibetanSubset-Regular.ttf"]="NotoSerifTibetan-VF.ttf"
    ["NotoSansCJKjpSubset-Regular.ttf"]="NotoSansCJKjpSubset-VF.ttf"
    ["NotoSansCJKkrSubset-Regular.ttf"]="NotoSansCJKkrSubset-VF.ttf"
    ["NotoSansCJKkrFull-Regular.ttf"]="NotoSansCJKkrFull-VF.ttf"
    ["NotoSansCJKscSubset-Regular.ttf"]="NotoSansCJKscSubset-VF.ttf"
)
for vf in "${!variable_font_urls[@]}"; do
    vf_sources["${vf%-VF.ttf}-Regular.ttf"]="$vf"
done

# CJK subsets are cut from the corresponding upstream CJK variable font.
declare -A cjk_subsets=(
    ["NotoSansCJKjpSubset-VF.ttf"]="NotoSansCJKjp-VF.ttf:NotoSansCJKjpSubset-Regular.ttf"
    ["NotoSansCJKkrSubset-VF.ttf"]="NotoSansCJKkr-VF.ttf:NotoSansCJKkrSubset-Regular.ttf"
    ["NotoSansCJKkrFull-VF.ttf"]="NotoSansCJKkr-VF.ttf:NotoSansCJKkrFull-Regular.ttf"
    ["NotoSansCJKscSubset-VF.ttf"]="NotoSansCJKsc-VF.ttf:NotoSansCJKscSubset-Regular.ttf"
)

prepare_variable_sources() {
    local vf source_vf reference outname
    local -a spec

    cd cache/
    for vf in "${!variable_font_urls[@]}"; do
        download_url "${variable_font_urls[$vf]}" "$vf"
    done
    for vf in "${!cjk_vf_urls[@]}"; do
        download_url "${cjk_vf_urls[$vf]}" "$vf"
    done
    cd "$OLDPWD"

    for vf in "${!variable_font_urls[@]}"; do
        for weight in 300 400 700; do
            outname="cache/${vf%.ttf}-$weight.ttf"
            if [[ ! -e "$outname" ]]; then
                echo "Instancing $vf at weight $weight. Current time: $(date)."
                python3 ./variable_font.py instance "cache/$vf" "$weight" "$outname"
            fi
        done
    done

    for vf in "${!cjk_subsets[@]}"; do
        IFS=: read -r source_vf reference <<< "${cjk_subsets[$vf]}"
        if [[ ! -e "cache/$vf" ]]; then
            echo "Subsetting $source_vf for $vf. Current time: $(date)."
            python3 ./variable_font.py subset-cjk "cache/$source_vf" "cache/$reference" "cache/$vf"
        fi
        for weight in 300 400 700; do
            outname="cache/${vf%.ttf}-$weight.ttf"
            if [[ ! -e "$outname" ]]; then
                echo "Instancing $vf at weight $weight. Current time: $(date)."
                python3 ./variable_font.py instance "cache/$vf" "$weight" "$outname"
            fi
        done
    done
}

# Replace variable-capable static fonts with their VF equivalents.
create_vf_list() {
    local src_name="$1" dst_name="$2" font
    local -n src="$src_name" dst="$dst_name"
    local -a out=()
    for font in "${src[@]}"; do
        if [[ -n "${vf_sources[$font]:-}" ]]; then
            out+=("${vf_sources[$font]}")
        else
            out+=("$font")
        fi
    done
    dst=("${out[@]}")
}

# Replace each -VF.ttf with the static instance for the given weight.
vf_weight_list() {
    local weight="$1" src_name="$2" dst_name="$3" font
    local -n src="$src_name" dst="$dst_name"
    local -a out=()
    for font in "${src[@]}"; do
        if [[ "$font" == *-VF.ttf ]]; then
            out+=("${font%.ttf}-$weight.ttf")
        else
            out+=("$font")
        fi
    done
    dst=("${out[@]}")
}

create_kurrent_vf_list() {
    local font
    local -a out=()
    for font in "${GoNotoCurrentVF[@]}"; do
        case "$font" in
            NotoSansSymbols-VF.ttf|NotoSansSymbols2-Regular.ttf|NotoSansMathSubset-Regular.ttf|NotoMusic-Regular.ttf)
                continue ;;
            NotoSansCJKkrSubset-VF.ttf)
                out+=("NotoSansCJKkrFull-VF.ttf") ;;
            *)
                out+=("$font") ;;
        esac
    done
    declare -ga GoNotoKurrentVF=("${out[@]}")
}

build_vf_font() {
    local name="$1" base_list="$2" weight inputs_name
    local -a weight_300_inputs weight_400_inputs weight_700_inputs
    for weight in 300 400 700; do
        inputs_name="weight_${weight}_inputs"
        vf_weight_list "$weight" "$base_list" "$inputs_name"
        local -n inputs="$inputs_name"
        echo "Generating cache/$name-VF-$weight.ttf. Current time: $(date)."
        go_build "cache/$name-VF-$weight.ttf" "${inputs[@]}"
        unset -n inputs
    done
    python3 ./variable_font.py build \
        "cache/$name-VF-300.ttf" "cache/$name-VF-400.ttf" \
        "cache/$name-VF-700.ttf" "$name-VF.ttf"
    edit_font_info "$name-VF.ttf"
}

# --- execution starts here ---
prepare_variable_sources

create_vf_list GoNotoCurrentRegular GoNotoCurrentVF
create_kurrent_vf_list

build_vf_font GoNotoCurrent GoNotoCurrentVF
build_vf_font GoNotoKurrent GoNotoKurrentVF
