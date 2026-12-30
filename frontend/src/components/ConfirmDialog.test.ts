import { mount } from "@vue/test-utils";
import { afterEach, describe, expect, it } from "vitest";
import { nextTick } from "vue";

import ConfirmDialog from "./ConfirmDialog.vue";

async function mountDialog(props: Record<string, unknown> = {}) {
  const wrapper = mount(ConfirmDialog, {
    props: {
      open: true,
      title: "放弃本次练习？",
      confirmText: "放弃练习",
      cancelText: "继续练习",
      danger: true,
      ...props,
    },
    slots: { default: "<p>放弃后本次练习不计分，且无法恢复。</p>" },
    attachTo: document.body,
  });
  await nextTick();
  await nextTick();
  return wrapper;
}

function panel(): HTMLElement | null {
  return document.body.querySelector(".confirm-dialog");
}

afterEach(() => {
  document.body.innerHTML = "";
});

describe("ConfirmDialog", () => {
  it("opens as alertdialog, renders slot and focuses the cancel button", async () => {
    const wrapper = await mountDialog();
    const dialog = panel()!;
    expect(dialog.getAttribute("role")).toBe("alertdialog");
    expect(dialog.getAttribute("aria-modal")).toBe("true");
    expect(dialog.getAttribute("aria-labelledby")).toBe("confirm-dialog-title");
    expect(dialog.textContent).toContain("放弃本次练习？");
    expect(dialog.textContent).toContain("放弃后本次练习不计分");
    const buttons = dialog.querySelectorAll("button");
    expect(buttons).toHaveLength(2);
    expect(document.activeElement).toBe(buttons[0]);
    expect(buttons[1]!.className).toContain("confirm-dialog__confirm--danger");
    wrapper.unmount();
  });

  it("emits cancel on Escape, backdrop click and cancel button", async () => {
    const wrapper = await mountDialog();
    const backdrop = document.body.querySelector(
      ".confirm-dialog__backdrop",
    ) as HTMLElement;
    backdrop.dispatchEvent(new MouseEvent("click", { bubbles: true }));
    document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape" }));
    const cancelButton = document.body.querySelectorAll("button")[0]!;
    cancelButton.click();
    expect(wrapper.emitted("cancel")).toHaveLength(3);
    expect(wrapper.emitted("confirm")).toBeUndefined();
    wrapper.unmount();
  });

  it("emits confirm from the confirm button and ignores input while busy", async () => {
    const wrapper = await mountDialog();
    const confirmButton = document.body.querySelectorAll("button")[1]!;
    confirmButton.click();
    expect(wrapper.emitted("confirm")).toHaveLength(1);

    await wrapper.setProps({ busy: true });
    const buttons = document.body.querySelectorAll("button");
    expect(buttons[0]!.disabled).toBe(true);
    expect(buttons[1]!.disabled).toBe(true);
    confirmButton.click();
    document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape" }));
    expect(wrapper.emitted("confirm")).toHaveLength(1);
    expect(wrapper.emitted("cancel")).toBeUndefined();
    wrapper.unmount();
  });

  it("cycles Tab focus between cancel and confirm buttons", async () => {
    const wrapper = await mountDialog();
    const [cancel, confirm] = Array.from(
      document.body.querySelectorAll("button"),
    );
    cancel!.focus();
    document.dispatchEvent(
      new KeyboardEvent("keydown", { key: "Tab", cancelable: true }),
    );
    expect(document.activeElement).toBe(confirm);
    document.dispatchEvent(
      new KeyboardEvent("keydown", { key: "Tab", cancelable: true }),
    );
    expect(document.activeElement).toBe(cancel);
    document.dispatchEvent(
      new KeyboardEvent("keydown", {
        key: "Tab",
        shiftKey: true,
        cancelable: true,
      }),
    );
    expect(document.activeElement).toBe(confirm);
    wrapper.unmount();
  });

  it("restores focus to the trigger after closing", async () => {
    const trigger = document.createElement("button");
    document.body.appendChild(trigger);
    trigger.focus();
    const wrapper = await mountDialog({ open: false });
    expect(panel()).toBeNull();
    await wrapper.setProps({ open: true });
    await nextTick();
    await nextTick();
    expect(panel()).not.toBeNull();
    expect(document.activeElement).not.toBe(trigger);

    await wrapper.setProps({ open: false });
    await nextTick();
    expect(panel()).toBeNull();
    expect(document.activeElement).toBe(trigger);
    wrapper.unmount();
  });
});
