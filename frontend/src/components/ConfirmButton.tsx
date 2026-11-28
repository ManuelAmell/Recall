import { useEffect, useRef, useState } from "react";

interface ConfirmButtonProps {
  label: string;
  confirmLabel: string;
  pendingLabel: string;
  disabled?: boolean;
  buttonRef?: (node: HTMLButtonElement | null) => void;
  shortcut?: string;
  onConfirm: () => Promise<void>;
}

export function ConfirmButton({ label, confirmLabel, pendingLabel, disabled, buttonRef, shortcut, onConfirm }: ConfirmButtonProps) {
  const [armed, setArmed] = useState(false);
  const [pending, setPending] = useState(false);
  const timer = useRef<number | undefined>(undefined);
  useEffect(() => () => window.clearTimeout(timer.current), []);

  async function handleClick() {
    window.clearTimeout(timer.current);
    if (!armed) {
      setArmed(true);
      timer.current = window.setTimeout(() => setArmed(false), 4000);
      return;
    }

    setArmed(false);
    setPending(true);
    try {
      await onConfirm();
    } finally {
      setPending(false);
    }
  }

  return <button ref={buttonRef} aria-keyshortcuts={shortcut} type="button" className="button button-danger" disabled={disabled || pending}
    onClick={() => void handleClick()}>{pending ? pendingLabel : armed ? confirmLabel : label}</button>;
}
