import { useChatStore } from "../../stores/chatStore";
import { MessageItem } from "./MessageItem";
import { ToolCallView } from "./ToolCallView";

export function MessageList() {
  const items = useChatStore((state) => state.items);
  const activeThreadId = useChatStore((state) => state.activeThreadId);

  if (activeThreadId === null) {
    return <div className="p-6 text-sm text-zinc-500">Start a conversation from the sidebar.</div>;
  }

  return (
    <div className="flex flex-col gap-3 p-4">
      {items.map((item) =>
        item.kind === "message" ? (
          <MessageItem key={item.id} item={item} />
        ) : (
          <ToolCallView key={item.id} item={item} />
        ),
      )}
    </div>
  );
}
