#!/usr/bin/env bash
# Sign Windows executables with the organisation's code-signing certificate (Authenticode).
#
#   bash build_exe/sign.sh FILE.exe [FILE2.exe ...]
#
# Nothing is signed (and the build goes on) unless a certificate is configured:
#   SIGN_THUMBPRINT   SHA-1 thumbprint of a certificate in the Windows certificate store, e.g. on
#                     the USB token / HSM delivered with an OV or EV certificate (the usual case
#                     since June 2023, when private keys of code-signing certificates had to move
#                     to hardware), or
#   SIGN_PFX          path of a .pfx file, with its password in SIGN_PFX_PASSWORD (never commit
#                     either of them).
# Optional:
#   SIGNTOOL          path of signtool.exe (default: newest one in the Windows 10/11 SDK)
#   SIGN_TIMESTAMP    RFC 3161 time-stamp server (default: DigiCert); time-stamping keeps the
#                     signature valid after the certificate expires.
# See docs/CODE_SIGNING_ar.md.
set -euo pipefail

if [[ -z "${SIGN_THUMBPRINT:-}" && -z "${SIGN_PFX:-}" ]]; then
    echo "sign.sh: no certificate configured (SIGN_THUMBPRINT / SIGN_PFX) - left unsigned: $*"
    exit 0
fi

if [[ -z "${SIGNTOOL:-}" ]]; then
    SIGNTOOL="$(ls -d "/c/Program Files (x86)/Windows Kits/10/bin/"10.*/x64/signtool.exe 2>/dev/null | sort -V | tail -1 || true)"
fi
if [[ -z "$SIGNTOOL" || ! -f "$SIGNTOOL" ]]; then
    echo "sign.sh: signtool.exe not found - install the Windows SDK (Signing Tools) or set SIGNTOOL" >&2
    exit 1
fi
TS="${SIGN_TIMESTAMP:-http://timestamp.digicert.com}"

if [[ -n "${SIGN_THUMBPRINT:-}" ]]; then
    CERT=(/sha1 "$SIGN_THUMBPRINT")
else
    CERT=(/f "$SIGN_PFX" /p "${SIGN_PFX_PASSWORD:-}")
fi

for f in "$@"; do
    # MSYS2_ARG_CONV_EXCL: stop Git Bash from turning /fd, /tr ... into paths
    MSYS2_ARG_CONV_EXCL="*" "$SIGNTOOL" sign /fd sha256 /tr "$TS" /td sha256 \
        /d "RadRiskMap" "${CERT[@]}" "$(cygpath -w "$f")" > /dev/null
    MSYS2_ARG_CONV_EXCL="*" "$SIGNTOOL" verify /pa /q "$(cygpath -w "$f")"
    echo "signed: $f"
done
