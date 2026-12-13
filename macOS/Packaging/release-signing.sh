# Sourced by build-dmg.sh in a private staging directory.
# Never infer publisher trust from a locally generated signature.
sign_identity="-"
notary_profile=""
signing_keychain=""
old_keychain=""
prepare_signing() {
    if [[ -n ${LB_CERT_P12_BASE64:-} ]]; then
        : "${LB_CERT_PASSWORD:?Certificate password required}"
        signing_keychain="$work/release.keychain-db"
        local password
        password=$(openssl rand -hex 32)
        old_keychain=$(security default-keychain -d user | tr -d '" ' )
        security create-keychain -p "$password" "$signing_keychain"
        security set-keychain-settings -lut 1800 "$signing_keychain"
        security unlock-keychain -p "$password" "$signing_keychain"
        security default-keychain -d user -s "$signing_keychain"
        printf '%s' "$LB_CERT_P12_BASE64" | base64 -D > "$work/app.p12"
        security import "$work/app.p12" -k "$signing_keychain" -P "$LB_CERT_PASSWORD" -T /usr/bin/codesign
        security set-key-partition-list -S apple-tool:,apple:,codesign: -s -k "$password" "$signing_keychain" >/dev/null
        sign_identity=$(security find-identity -v -p codesigning "$signing_keychain" | awk '/Developer ID Application:/ { print $2; exit }')
        [[ "$sign_identity" =~ ^[0-9A-Fa-f]{40}$ ]] || { echo 'No valid Developer ID Application certificate'; exit 1; }
    elif [[ -n ${LB_SIGN_IDENTITY:-} ]]; then
        sign_identity="$LB_SIGN_IDENTITY"
    fi
    if [[ "$sign_identity" != "-" ]]; then
        if [[ -n ${LB_NOTARY_PROFILE:-} ]]; then
            notary_profile="$LB_NOTARY_PROFILE"
        else
            : "${LB_APPLE_ID:?Apple ID required}" "${LB_TEAM_ID:?Team ID required}" "${LB_APP_PASSWORD:?App-specific password required}"
            [[ -n "$signing_keychain" ]] || { echo "Configure LB_NOTARY_PROFILE for local signing"; exit 1; }
            notary_profile="LocalBench-release"
            xcrun notarytool store-credentials "$notary_profile" --apple-id "$LB_APPLE_ID" \
                --team-id "$LB_TEAM_ID" --password "$LB_APP_PASSWORD" --keychain "$signing_keychain"
        fi
        echo 'Developer ID signing and notarization enabled'
    else
        echo 'Ad hoc distribution. No Developer ID signing certificate configured.'
    fi
    unset LB_CERT_PASSWORD LB_CERT_P12_BASE64 LB_APP_PASSWORD LB_APPLE_ID LB_TEAM_ID
    export LB_CODESIGN="$sign_identity"
}
release_sign() {
    if [[ "$sign_identity" == "-" ]]; then
        codesign --force --timestamp=none --sign - "$1"
    else
        codesign --force --options runtime --timestamp --sign "$sign_identity" "$1"
    fi
}
notarize_release() {
    [[ -n "$notary_profile" ]] || return 0
    local artifact="$1"
    if [[ "$1" == *.app ]]; then
        artifact="$work/LocalBench.zip"
        ditto -c -k --keepParent "$1" "$artifact"
    else
        release_sign "$1"
    fi
    local options=(--keychain-profile "$notary_profile" --wait --output-format json)
    if [[ -n "$signing_keychain" ]]; then options+=(--keychain "$signing_keychain"); fi
    xcrun notarytool submit "$artifact" "${options[@]}" > "$work/notary.json"
    [[ $(plutil -extract status raw -o - "$work/notary.json") == Accepted ]]
    xcrun stapler staple "$1"
    xcrun stapler validate "$1"
}
finish_signing() {
    if [[ -n "$signing_keychain" ]]; then
        if [[ -n "$old_keychain" ]]; then security default-keychain -d user -s "$old_keychain"; fi
        security delete-keychain "$signing_keychain"
    fi
}

release_sign_widget() {
    if [[ "$sign_identity" == "-" ]]; then
        codesign --force --timestamp=none --entitlements Packaging/widget.entitlements --sign - "$1"
    else
        codesign --force --options runtime --timestamp --entitlements Packaging/widget.entitlements --sign "$sign_identity" "$1"
    fi
}
