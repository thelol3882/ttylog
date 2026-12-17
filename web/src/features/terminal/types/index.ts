export interface TerminalLine {
  id: string;
  ansi: string;
}

export interface InteractivePrompt {
  kind: "login" | "register";
  step: "nick" | "password" | "confirm" | "bio";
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
