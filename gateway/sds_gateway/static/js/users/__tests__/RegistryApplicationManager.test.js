/**
 * @jest-environment jsdom
 */

const {
    RegistryApplicationManager,
} = require("../RegistryApplicationManager.js")

describe("RegistryApplicationManager", () => {
    beforeEach(() => {
        document.body.innerHTML = `
            <div id="registryChallengeTokenModal">
                <code id="registry-challenge-token">token-abc</code>
                <button type="button"
                        class="btn btn-outline-primary registry-challenge-copy-btn"
                        data-clipboard-target="#registry-challenge-token">
                    <i class="bi bi-clipboard"></i> Copy
                </button>
            </div>
        `
        global.window.UserInputController = {
            copyTextToClipboard: jest.fn().mockResolvedValue(undefined),
        }
    })

    test("copy button copies token text from code element", async () => {
        RegistryApplicationManager.attachChallengeTokenCopyButton(
            document.getElementById("registryChallengeTokenModal"),
        )
        const button = document.querySelector(".registry-challenge-copy-btn")
        button.click()
        await Promise.resolve()
        expect(
            global.window.UserInputController.copyTextToClipboard,
        ).toHaveBeenCalledWith("token-abc")
    })
})
