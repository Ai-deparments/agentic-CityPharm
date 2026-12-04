/* A labelled input, and a password one: a button shows what was typed, and a line says when Caps Lock is on. */
import { useRef, useState, type InputHTMLAttributes, type KeyboardEvent } from "react";
import { Icon } from "./Icon";

type Input = Omit<InputHTMLAttributes<HTMLInputElement>, "id" | "type" | "value" | "onChange">;

interface FieldProps extends Input {
  id: string;
  label: string;
  value: string;
  onValue: (value: string) => void;
}

export function TextField({ id, label, value, onValue, ...rest }: FieldProps) {
  return (
    <label className="field-row" htmlFor={id}>
      <span>{label}</span>
      <span className="input-wrap">
        <input id={id} name={id} type="text" spellCheck={false} value={value} onChange={(e) => onValue(e.target.value)} {...rest} />
      </span>
    </label>
  );
}

interface PasswordProps extends FieldProps {
  show: string;
  hide: string;
  capsLock: string;
}

export function PasswordField({ id, label, value, onValue, show, hide, capsLock, ...rest }: PasswordProps) {
  const [visible, setVisible] = useState(false);
  const [caps, setCaps] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  const watchCaps = (e: KeyboardEvent<HTMLInputElement>) => setCaps(e.getModifierState("CapsLock"));
  const toggle = () => {
    setVisible((v) => !v);
    input.current?.focus();                                       // back to typing
  };
  return (
    <label className="field-row" htmlFor={id}>
      <span>{label}</span>
      <span className="input-wrap">
        <Icon name="lock" />
        <input ref={input} id={id} name={id} type={visible ? "text" : "password"} spellCheck={false} value={value}
               onChange={(e) => onValue(e.target.value)} onKeyUp={watchCaps} onKeyDown={watchCaps} {...rest} />
        <button type="button" className={visible ? "reveal on" : "reveal"} aria-label={visible ? hide : show}
                aria-pressed={visible} onClick={toggle}>
          <Icon name="eye" />
        </button>
      </span>
      {caps && <small className="caps">{capsLock}</small>}
    </label>
  );
}
