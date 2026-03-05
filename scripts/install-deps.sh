#!/usr/bin/env bash
set -euo pipefail

echo "=== Voice-to-Text: System Dependency Installer ==="
echo ""

detect_distro() {
    if [ -f /etc/os-release ]; then
        . /etc/os-release
        echo "$ID"
    elif command -v lsb_release &>/dev/null; then
        lsb_release -si | tr '[:upper:]' '[:lower:]'
    else
        echo "unknown"
    fi
}

DISTRO=$(detect_distro)
echo "Detected distribution: $DISTRO"
echo ""

install_ubuntu_debian() {
    echo "Installing dependencies for Ubuntu/Debian..."
    sudo apt-get update
    sudo apt-get install -y \
        portaudio19-dev \
        python3-dev \
        python3-venv \
        xdotool \
        xclip \
        libnotify-bin \
        libgirepository1.0-dev \
        gir1.2-ayatanaappindicator3-0.1 2>/dev/null || true
    echo "Done."
}

install_fedora() {
    echo "Installing dependencies for Fedora..."
    sudo dnf install -y \
        portaudio-devel \
        python3-devel \
        xdotool \
        xclip \
        libnotify
    echo "Done."
}

install_arch() {
    echo "Installing dependencies for Arch Linux..."
    sudo pacman -S --noconfirm \
        portaudio \
        python \
        xdotool \
        xclip \
        libnotify
    echo "Done."
}

install_opensuse() {
    echo "Installing dependencies for openSUSE..."
    sudo zypper install -y \
        portaudio-devel \
        python3-devel \
        xdotool \
        xclip \
        libnotify-tools
    echo "Done."
}

case "$DISTRO" in
    ubuntu|debian|pop|linuxmint|elementary)
        install_ubuntu_debian
        ;;
    fedora|rhel|centos|rocky|alma)
        install_fedora
        ;;
    arch|manjaro|endeavouros)
        install_arch
        ;;
    opensuse*)
        install_opensuse
        ;;
    *)
        echo "Unsupported distribution: $DISTRO"
        echo ""
        echo "Please install the following packages manually:"
        echo "  - portaudio (development headers)"
        echo "  - python3 (3.10+) with dev headers"
        echo "  - xdotool"
        echo "  - xclip"
        echo "  - libnotify (notify-send)"
        exit 1
        ;;
esac

echo ""
echo "=== Verifying installed tools ==="

check_tool() {
    if command -v "$1" &>/dev/null; then
        echo "  ✓ $1"
    else
        echo "  ✗ $1 (NOT FOUND)"
    fi
}

check_tool python3
check_tool xdotool
check_tool xclip
check_tool notify-send

echo ""
echo "System dependencies installed successfully."
echo ""
echo "Next steps:"
echo "  1. cd $(dirname "$(dirname "$(readlink -f "$0")")")"
echo "  2. python3 -m venv .venv"
echo "  3. source .venv/bin/activate"
echo "  4. pip install -e ."
echo "  5. voice-to-text --download-model base"
echo "  6. voice-to-text"
