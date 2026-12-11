"""Read and revalidate a single editable UI Automation selection.
Create and use the reader on the same COM-initialized thread.
"""
from dataclasses import dataclass, field

class SelectionUnavailable(RuntimeError):
    pass

class UnsafeSelection(RuntimeError):
    pass

@dataclass(frozen=True)
class Selection:
    element: object = field(repr=False)
    text_range: object = field(repr=False)
    text: str = field(repr=False)

class SelectionReader:
    def __init__(self, automation, api):
        self.automation = automation
        self.api = api

    @classmethod
    def create(cls):
        from comtypes.client import CreateObject, GetModule
        GetModule('UIAutomationCore.dll')
        from comtypes.gen import UIAutomationClient as UIA
        return cls(CreateObject(UIA.CUIAutomation, interface=UIA.IUIAutomation), UIA)

    def read(self):
        element = self.automation.GetFocusedElement()
        if not element:
            raise UnsafeSelection('No focused element.')
        if element.CurrentIsPassword or not element.CurrentIsEnabled or not element.CurrentHasKeyboardFocus:
            raise UnsafeSelection('Focused element is not eligible.')
        pattern = element.GetCurrentPattern(self.api.UIA_TextPatternId)
        if not pattern:
            raise SelectionUnavailable('TextPattern unavailable.')
        ranges = pattern.QueryInterface(self.api.IUIAutomationTextPattern).GetSelection()
        if not ranges or ranges.Length == 0:
            raise SelectionUnavailable('No exposed selection.')
        if ranges.Length != 1:
            raise UnsafeSelection('Multiple selected ranges.')
        text_range = ranges.GetElement(0)
        text = text_range.GetText(4097)
        if not text:
            raise SelectionUnavailable('No exposed selected text.')
        if len(text) > 4096:
            raise UnsafeSelection('Selection exceeds limit.')
        readonly = text_range.GetAttributeValue(self.api.UIA_IsReadOnlyAttributeId)
        if readonly is not False and not (type(readonly) is int and readonly == 0):
            raise UnsafeSelection('Selection is read-only or editability is unknown.')
        return Selection(element, text_range.Clone(), text)

    def revalidate(self, original):
        current = self.read()
        if not self.automation.CompareElements(original.element, current.element):
            raise UnsafeSelection('Focused element changed.')
        if original.text != current.text or not original.text_range.Compare(current.text_range):
            raise UnsafeSelection('Selection changed.')
