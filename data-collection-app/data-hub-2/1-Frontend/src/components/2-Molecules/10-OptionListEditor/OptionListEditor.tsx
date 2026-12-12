// 選択肢の編集: 1行ずつ入力し、行を足す・消す(上限は max 個)
import { Button } from "../../1-Atoms/01-Button/Button";
import { IconButton } from "../../1-Atoms/04-IconButton/IconButton";
import { TextField } from "../../1-Atoms/05-TextField/TextField";
import styles from "./OptionListEditor.module.css";

interface OptionListEditorProps {
  options: string[];
  onChange: (options: string[]) => void;
  max: number;
}

export function OptionListEditor({ options, onChange, max }: OptionListEditorProps) {
  const update = (index: number, text: string) => onChange(options.map((option, position) => (position === index ? text : option)));
  return (
    <div>
      {options.map((option, index) => (
        <div key={index} className={styles.row}>
          <TextField value={option} maxLength={40} placeholder={`選択肢 ${index + 1}`} onChange={(event) => update(index, event.target.value)} />
          <IconButton icon="close" label={`選択肢 ${index + 1} を消す`} onClick={() => onChange(options.filter((_, position) => position !== index))} />
        </div>
      ))}
      <Button variant="secondary" disabled={options.length >= max} onClick={() => onChange([...options, ""])}>+ 選択肢を足す</Button>
    </div>
  );
}
