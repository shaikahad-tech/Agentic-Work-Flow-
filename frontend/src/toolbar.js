// toolbar.js

import { DraggableNode } from './draggableNode';

const NODE_PALETTE = [
  { type: 'customInput', label: 'Input', icon: '⇥' },
  { type: 'llm', label: 'LLM', icon: '✦' },
  { type: 'customOutput', label: 'Output', icon: '⇤' },
  { type: 'text', label: 'Text', icon: '¶' },
  { type: 'api', label: 'API', icon: '⇄' },
  { type: 'condition', label: 'Condition', icon: '⑂' },
  { type: 'math', label: 'Math', icon: '∑' },
  { type: 'delay', label: 'Delay', icon: '◷' },
  { type: 'note', label: 'Note', icon: '✎' },
];

export const PipelineToolbar = ({ enableApiRequests }) => {
    return (
        <div className="toolbar">
            <span className="toolbar-hint">Drag nodes onto the canvas, then connect an output on the right to an input on the left.</span>
            <div className="toolbar-nodes">
                {NODE_PALETTE.filter(({ type }) => type !== 'api' || enableApiRequests).map((node) => (
                    <DraggableNode key={node.type} {...node} />
                ))}
            </div>
        </div>
    );
};
