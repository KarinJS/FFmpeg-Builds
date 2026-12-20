#!/bin/bash
set -xe
shopt -s globstar
cd "$(dirname "$0")"
source util/vars.sh

source "variants/${TARGET}-${VARIANT}.sh"

for addin in ${ADDINS[*]}; do
    source "addins/${addin}.sh"
done

if docker info -f "{{println .SecurityOptions}}" | grep rootless >/dev/null 2>&1; then
    UIDARGS=()
else
    UIDARGS=( -u "$(id -u):$(id -g)" )
fi

rm -rf ffbuild
mkdir ffbuild

FFMPEG_REPO="${FFMPEG_REPO:-https://github.com/FFmpeg/FFmpeg.git}"
FFMPEG_REPO="${FFMPEG_REPO_OVERRIDE:-$FFMPEG_REPO}"
GIT_BRANCH="${GIT_BRANCH:-master}"
GIT_BRANCH="${GIT_BRANCH_OVERRIDE:-$GIT_BRANCH}"


BUILD_SCRIPT="$(mktemp)"
trap "rm -f -- '$BUILD_SCRIPT'" EXIT

RPATH_LDEXEFLAGS=''
if [[ "$ADDINS_STR" =~ ^(6[.]1|7[.]1|9[.][01])$ ]]; then
    # makeimage.sh --load 的本地镜像自带 RPATH。CI 使用计划阶段固定的上游镜像。
    if [[ -n "$FFBUILD_REMOTE_IMAGE" ]] || ! docker image inspect "$IMAGE" >/dev/null 2>&1; then
        IMAGE="${FFBUILD_REMOTE_IMAGE:-$(ffbuild_remote_image)}"
        # 新镜像将动态库搜索路径交给构建脚本设置。
        if [[ $TARGET == linux* && $VARIANT == *shared* ]]; then
            RPATH_LDEXEFLAGS=' -Wl,-rpath,\\\$\$ORIGIN/../lib'
        fi
    fi
elif [[ -n "$FFBUILD_REMOTE_IMAGE" ]]; then
    IMAGE="$FFBUILD_REMOTE_IMAGE"
fi

CLONE_FLAGS="--filter=blob:none"
if [[ -n "$FFBUILD_SOURCE_SHA" ]]; then
    [[ "$FFBUILD_SOURCE_SHA" =~ ^[a-f0-9]{40}$ ]] || exit 1
    CLONE_FLAGS="--depth=1 --single-branch"
fi

cat <<EOF >"$BUILD_SCRIPT"
    set -xe
    cd /ffbuild
    rm -rf ffmpeg prefix

    SECONDS=0
    git clone $CLONE_FLAGS --branch='$GIT_BRANCH' '$FFMPEG_REPO' ffmpeg
    cd ffmpeg
    if [[ -n "$FFBUILD_SOURCE_SHA" ]]; then
        [[ "\$(git rev-parse HEAD)" == "$FFBUILD_SOURCE_SHA" ]] || exit 1
    fi
    echo "source \${SECONDS}s"

    if [ -d "/patches/${FFMPEG_VERSION}" ]; then
        for p in "/patches/${FFMPEG_VERSION}"/*.patch; do
            [ -e "\$p" ] || continue
            git apply -v "\$p"
        done
    fi

    EXTRA_FF_CONFIGURE=""
    if [ -f "/patches/${FFMPEG_VERSION}/configure.flags" ]; then
        EXTRA_FF_CONFIGURE="\$(cat "/patches/${FFMPEG_VERSION}/configure.flags")"
    fi

    # 旧系列共用 8.1 工具链，保留原始源码 tag。逐项过滤，避免相邻选项漏删。
    case "$ADDINS_STR" in
        6.1|7.1)
            flags=()
            for flag in \$FF_CONFIGURE; do
                case "\$flag" in
                    --*-liboapv|--*-whisper) continue ;;
                    --*-liblcevc-dec)
                        [[ "$ADDINS_STR" == 7.1 ]] && flags+=(--disable-liblcevc-dec)
                        continue ;;
                    --*-libdvdread|--*-libdvdnav|--*-libvvenc)
                        [[ "$ADDINS_STR" == 6.1 ]] && continue ;;
                    --enable-libsvtav1|--enable-vapoursynth)
                        if [[ "$ADDINS_STR" == 6.1 ]]; then
                            flag="\${flag/--enable-/--disable-}"
                        fi ;;
                esac
                flags+=("\$flag")
            done
            FF_CONFIGURE="\${flags[*]}"
            ;;
    esac

    # 9.1 镜像启用了 libcurl，9.0 的 configure 尚不识别此选项。
    if [[ "$ADDINS_STR" == 9.0 ]]; then
        FF_CONFIGURE=" \$FF_CONFIGURE "
        FF_CONFIGURE="\${FF_CONFIGURE// --enable-libcurl / }"
    fi

    SECONDS=0
    ./configure --prefix=/ffbuild/prefix --pkg-config-flags="--static" \$FFBUILD_TARGET_FLAGS \$FF_CONFIGURE \$EXTRA_FF_CONFIGURE \
        --extra-cflags="\$FF_CFLAGS" --extra-cxxflags="\$FF_CXXFLAGS" --extra-libs="\$FF_LIBS" \
        --extra-ldflags="\$FF_LDFLAGS" --extra-ldexeflags="\$FF_LDEXEFLAGS"'$RPATH_LDEXEFLAGS' \
        --cc="\$CC" --cxx="\$CXX" --ar="\$AR" --ranlib="\$RANLIB" --nm="\$NM" \
        --extra-version="\$(date +%Y%m%d)"
    echo "configure \${SECONDS}s"
    SECONDS=0
    make -j\$(nproc)
    echo "make \${SECONDS}s"
    SECONDS=0
    make install install-doc
    echo "install \${SECONDS}s"
EOF

[[ -t 1 ]] && TTY_ARG="-t" || TTY_ARG=""

PATCH_MOUNT=()
[[ -d "$PWD/patches/ffmpeg" ]] && PATCH_MOUNT=( -v "$PWD/patches/ffmpeg":/patches )

docker run --rm -i $TTY_ARG "${UIDARGS[@]}" "${PATCH_MOUNT[@]}" -v "$PWD/ffbuild":/ffbuild -v "$BUILD_SCRIPT":/build.sh "$IMAGE" bash /build.sh

if [[ -n "$FFBUILD_OUTPUT_DIR" ]]; then
    mkdir -p "$FFBUILD_OUTPUT_DIR"
    package_variant ffbuild/prefix "$FFBUILD_OUTPUT_DIR"
    [[ -n "$LICENSE_FILE" ]] && cp "ffbuild/ffmpeg/$LICENSE_FILE" "$FFBUILD_OUTPUT_DIR/LICENSE.txt"
    rm -rf ffbuild
    exit 0
fi

case "${TARGET}" in
    win64)
        TARGET="win32-x64"
        ;;
    winarm64)
        TARGET="win32-arm64"
        ;;
    linux64)
        TARGET="linux-x64"
        ;;
    linuxarm64)
        TARGET="linux-arm64"
        ;;
    *)
        echo "Unknown target: ${TARGET}"
        exit 1
        ;;
esac

mkdir -p artifacts
ARTIFACTS_PATH="$PWD/artifacts"
BUILD_NAME="ffmpeg-${FFMPEG_VERSION}-${TARGET}-${VARIANT}"

mkdir -p "ffbuild/pkgroot/$BUILD_NAME"
package_variant ffbuild/prefix "ffbuild/pkgroot/$BUILD_NAME"

[[ -n "$LICENSE_FILE" ]] && cp "ffbuild/ffmpeg/$LICENSE_FILE" "ffbuild/pkgroot/$BUILD_NAME/LICENSE.txt"

cd ffbuild/pkgroot
OUTPUT_FNAME="${BUILD_NAME}.tar.xz"
SECONDS=0
docker run --rm -i $TTY_ARG "${UIDARGS[@]}" -v "${ARTIFACTS_PATH}":/out -v "${PWD}/${BUILD_NAME}":"/${BUILD_NAME}" -w / "$IMAGE" tar cJf "/out/${OUTPUT_FNAME}" "$BUILD_NAME"
echo "archive ${SECONDS}s"
cd -

rm -rf ffbuild

if [[ -n "$GITHUB_ACTIONS" ]]; then
    echo "build_name=${BUILD_NAME}" >> "$GITHUB_OUTPUT"
    echo "${OUTPUT_FNAME}" > "${ARTIFACTS_PATH}/${TARGET}-${VARIANT}.txt"
fi
