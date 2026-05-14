from pathlib import Path

import yaml

from butter.forms.schemas import FieldMap, FormMetadata, FormTemplate, SelectionRule


class FormNotFoundError(LookupError):
    pass


class FormTemplateStore:
    def __init__(self, root: Path) -> None:
        self._root = Path(root)

    def get(self, form_id: str) -> FormTemplate:
        d = self._root / form_id
        if not d.is_dir():
            raise FormNotFoundError(form_id)
        metadata = FormMetadata.model_validate(yaml.safe_load((d / "form.yaml").read_text()))
        selection = SelectionRule.model_validate(yaml.safe_load((d / "selection.yaml").read_text()))
        field_map = FieldMap.model_validate(yaml.safe_load((d / "field_map.yaml").read_text()))
        return FormTemplate(
            metadata=metadata,
            selection=selection,
            field_map=field_map,
            blank_pdf_path=str((d / "blank.pdf").resolve()),
        )

    def all(self) -> list[FormTemplate]:
        out: list[FormTemplate] = []
        if not self._root.is_dir():
            return out
        for entry in sorted(self._root.iterdir()):
            if not entry.is_dir():
                continue
            if not (entry / "form.yaml").is_file():
                continue
            out.append(self.get(entry.name))
        return out

    def blank_pdf_bytes(self, form_id: str) -> bytes:
        tmpl = self.get(form_id)
        return Path(tmpl.blank_pdf_path).read_bytes()
