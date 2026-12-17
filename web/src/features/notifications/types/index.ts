export interface NotificationItem {
  id: string;
  type: string;
  title: string;
  body: string;
  data: Record<string, unknown>;
  is_read: boolean;
  created_at: string;
}

export interface NotificationPage {
  count: number;
  results: NotificationItem[];
}

export interface EpollEvent {
  id: string;
  receivedAt: string;
  fd: number;
  topic: string;
  type: string;
  title: string;
  body: string;
  read: boolean;
  rawLine: string;
}
