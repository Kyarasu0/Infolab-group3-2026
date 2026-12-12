// 利用者: ID の検査・表示名の組み立て・前回選んだ利用者の記憶(描画に関係しない)
const STORAGE_KEY = "data-hub-2:selected-user-id";

// ID の書き方の説明(登録の入力欄に出す)
export const USER_ID_HINT = "英数字と - _、32文字まで。大文字は小文字になります。計測データのフォルダ名になります";

// ID として使えるか(サーバーは、小文字にそろえる。大文字は、入力できる)
export const isValidUserId = (userId: string): boolean => /^[A-Za-z0-9_-]{1,32}$/.test(userId);

// 「表示名（id）」の形。表示名が空なら、id だけ
export const formatUser = (userId: string, displayName: string): string => (displayName ? `${displayName}（${userId}）` : userId);

// 前回選んだ利用者のid(記憶が使えなければ null)
export function loadSelectedUserId(): string | null {
  try {
    return localStorage.getItem(STORAGE_KEY);
  } catch {
    return null;
  }
}

export function saveSelectedUserId(userId: string | null): void {
  try {
    if (userId === null) localStorage.removeItem(STORAGE_KEY);
    else localStorage.setItem(STORAGE_KEY, userId);
  } catch {
    // 記憶できなくても、使うのに困らない
  }
}
