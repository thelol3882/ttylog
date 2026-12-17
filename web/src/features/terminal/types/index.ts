export interface TerminalLine {
  id: string;
  ansi: string;
}

export interface InteractivePrompt {
  kind: "login" | "register" | "mfa_login" | "mfa_enable" | "mfa_disable" | "mfa_codes";
  step: "nick" | "password" | "confirm" | "bio" | "code" | "ack_codes" | "proof";
  label: string;
  masked: boolean;
  nick?: string;
  password?: string;
}

export interface PostDisplayData {
  seq_id: number;
  author_nick: string;
  body: string;
  reply_to_seq_id: number | null;
  reply_to_nick: string | null;
  reply_count: number;
  likes_count?: number;
  liked_by_me?: boolean;
  version?: number;
  edited?: boolean;
  created_at: string;
}

export interface WhoisDisplayData {
  nick: string;
  bio: string;
  created_at: string;
  posts_count: number;
  followers_count: number;
  following_count: number;
  is_following: boolean;
  subdomain_url: string;
}

export interface TagStatDisplay {
  tag: string;
  posts_count: number;
}

export interface OnlineUserDisplay {
  nick: string;
  idle_seconds: number;
}

export interface SessionDisplay {
  id: string;
  device_name?: string | null;
  ip_address?: string | null;
  created_at: string;
  last_used_at?: string | null;
  is_current?: boolean;
}

export interface PasskeyDisplay {
  id: string;
  name: string;
  created_at: string;
  last_used_at?: string | null;
}
