import { useId } from 'react';

export function Field({ label, name, id, error, required, hint, as: Component = 'input', children, ...props }) {
  const generatedId = useId();
  const fieldId = id || generatedId;
  return <label className="field" htmlFor={fieldId}><span className="field-label">{label}{required && <i> *</i>}</span>{Component === 'select' ? <select id={fieldId} name={name} required={required} aria-invalid={Boolean(error)} {...props}>{children}</select> : Component === 'textarea' ? <textarea id={fieldId} name={name} required={required} aria-invalid={Boolean(error)} {...props} /> : <Component id={fieldId} name={name} required={required} aria-invalid={Boolean(error)} {...props} />}{hint && !error && <small>{hint}</small>}{error && <small className="field-error">{error}</small>}</label>;
}
