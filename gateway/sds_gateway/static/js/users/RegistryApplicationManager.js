/**
 * Registry application detail (challenge token modal, copy).
 */
class RegistryApplicationManager {
    /**
     * Show one-time challenge token modal and wire copy control.
     */
    static initChallengeTokenModal() {
        const modalEl = document.getElementById("registryChallengeTokenModal")
        if (!modalEl || !window.bootstrap) {
            return
        }

        const modal = new window.bootstrap.Modal(modalEl, {
            backdrop: "static",
            keyboard: false,
        })
        modal.show()

        RegistryApplicationManager.attachChallengeTokenCopyButton(modalEl)
    }

    /**
     * @param {ParentNode} root
     */
    static attachChallengeTokenCopyButton(root) {
        const button = root.querySelector(".registry-challenge-copy-btn")
        const targetId = button?.getAttribute("data-clipboard-target")
        const codeEl = targetId ? document.querySelector(targetId) : null
        if (!button || !codeEl) {
            return
        }

        button.addEventListener("click", () => {
            const text = codeEl.textContent?.trim() ?? ""
            if (!text) {
                return
            }
            void RegistryApplicationManager.copyWithFeedback(text, button)
        })
    }

    /**
     * @param {string} text
     * @param {HTMLButtonElement} button
     */
    static async copyWithFeedback(text, button) {
        try {
            await window.UserInputController.copyTextToClipboard(text)
            RegistryApplicationManager.showCopySuccess(button)
        } catch (error) {
            console.error("Failed to copy verification token:", error)
        }
    }

    /**
     * @param {HTMLButtonElement} button
     */
    static showCopySuccess(button) {
        const originalHtml = button.innerHTML
        button.innerHTML = '<i class="bi bi-check"></i>'
        button.classList.add("btn-success")
        button.classList.remove("btn-outline-primary")

        setTimeout(() => {
            button.innerHTML = originalHtml
            button.classList.remove("btn-success")
            button.classList.add("btn-outline-primary")
        }, 2000)
    }
}

window.RegistryApplicationManager = RegistryApplicationManager

if (typeof module !== "undefined" && module.exports) {
    module.exports = { RegistryApplicationManager }
}
