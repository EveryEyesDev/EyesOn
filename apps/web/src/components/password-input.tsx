"use client";

import { useEffect, useRef, useState, type InputHTMLAttributes } from "react";

import { inputClass } from "@/lib/ui";

import Icon from "./icons";

type Props = Omit<InputHTMLAttributes<HTMLInputElement>, "type" | "className">;

// A password field with the eye to see what you type. It always goes back to
// dots when the form is submitted: so the password does not stay visible on
// screen after logging in or changing it.
export default function PasswordInput(props: Props) {
  const [visible, setVisible] = useState(false);
  const input = useRef<HTMLInputElement>(null);

  useEffect(() => {
    const form = input.current?.form;
    if (!form) return;
    const hide = () => setVisible(false);
    form.addEventListener("submit", hide);
    return () => form.removeEventListener("submit", hide);
  }, []);

  return (
    <div className="relative">
      <input
        {...props}
        ref={input}
        type={visible ? "text" : "password"}
        // No autocorrect while the password is visible.
        autoCapitalize="none"
        autoCorrect="off"
        spellCheck={false}
        className={`${inputClass} pr-11`}
      />
      <button
        type="button"
        onClick={() => setVisible(!visible)}
        aria-label={visible ? "Nascondi la password" : "Mostra la password"}
        aria-pressed={visible}
        title={visible ? "Nascondi la password" : "Mostra la password"}
        className="absolute inset-y-0 right-0 flex w-11 items-center justify-center rounded-r-lg text-neutral-400 transition-colors hover:text-neutral-950 focus-visible:text-neutral-950"
      >
        <Icon name={visible ? "occhio-chiuso" : "occhio"} size={18} />
      </button>
    </div>
  );
}
