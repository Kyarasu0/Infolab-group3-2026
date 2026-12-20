// 画面全体(1ページ): モードの切り替え(入力 / フォーム作成 / 登録)と、それぞれの画面
import { useCatalog } from "./useCatalog";
import { useActions } from "./useActions";
import { useNavigation } from "./useNavigation";
import { useSession } from "./useSession";
import { useTemplates } from "./useTemplates";
import { BuildMode } from "./BuildMode";
import { InputMode } from "./InputMode";
import { RegisterMode } from "./RegisterMode";
import { AppShell } from "../../4-Templates/01-AppShell/AppShell";

export function Home() {
  const actions = useActions();
  const navigation = useNavigation();
  const catalog = useCatalog(actions.fail);
  const sessionState = useSession(actions.fail);
  const templateState = useTemplates();
  const loading = !catalog.loaded || !sessionState.loaded;

  return (
    <AppShell mode={navigation.mode} onModeChange={navigation.changeMode} inputBusy={sessionState.session !== null}
      error={actions.error} onDismissError={actions.clearError} toast={actions.toast}>
      {loading && <p>読み込み中…</p>}
      {!loading && navigation.mode === "input" && (
        <InputMode forms={catalog.forms} users={catalog.users} environments={catalog.environments} sessionState={sessionState} reloadCatalog={catalog.reload} actions={actions} />
      )}
      {!loading && navigation.mode === "build" && (
        <BuildMode features={catalog.features} forms={catalog.forms} templates={templateState.templates} reloadTemplates={templateState.reload} reload={catalog.reload} navigation={navigation} actions={actions} />
      )}
      {!loading && navigation.mode === "register" && (
        <RegisterMode users={catalog.users} environments={catalog.environments} reload={catalog.reload} navigation={navigation} actions={actions}
          onSessionStarted={async () => { await sessionState.refresh(); navigation.changeMode("input"); }} />
      )}
    </AppShell>
  );
}
