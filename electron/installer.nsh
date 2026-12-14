; Limpeza do instalador: fecha o app antigo, tira atalhos mortos e sobras de versões anteriores
; antes de gravar os arquivos novos.
; A pasta de dados das contas, em %LOCALAPPDATA%, não é tocada em nenhum passo.

; As pastas viram parâmetro para o teste rodar a limpeza numa pasta de mentira.
!ifndef PIM_DESKTOP
  !define PIM_DESKTOP "$DESKTOP"
  !define PIM_PROGRAMS "$SMPROGRAMS"
  !define PIM_LOCAL "$LOCALAPPDATA"
!endif

; Só atalhos com os nomes que este app já usou.
!macro pimRemoveShortcuts DIR
  Delete "${DIR}\PokeIdle Manager*.lnk"
  Delete "${DIR}\PokeIdleManager*.lnk"
  Delete "${DIR}\PokeIdle Bot*.lnk"
!macroend

!macro pimClean
  !insertmacro pimRemoveShortcuts "${PIM_DESKTOP}"
  !insertmacro pimRemoveShortcuts "${PIM_PROGRAMS}"
  !insertmacro pimRemoveShortcuts "${PIM_PROGRAMS}\PokeIdle Manager"
  RMDir "${PIM_PROGRAMS}\PokeIdle Manager"

  ; O programa da versão anterior (instalador Inno Setup).
  ${If} "$INSTDIR" != "${PIM_LOCAL}\Programs\PokeIdleManager"
    RMDir /r "${PIM_LOCAL}\Programs\PokeIdleManager\_internal"
    Delete "${PIM_LOCAL}\Programs\PokeIdleManager\PokeIdleManager.exe"
    Delete "${PIM_LOCAL}\Programs\PokeIdleManager\unins000.*"
    RMDir "${PIM_LOCAL}\Programs\PokeIdleManager"
  ${EndIf}

  ; Arquivos da versão instalada. Só quando a pasta é mesmo deste app; o desinstalador antigo fica.
  ${If} ${FileExists} "$INSTDIR\resources\app.asar"
    RMDir /r "$INSTDIR\resources"
    RMDir /r "$INSTDIR\locales"
    Delete "$INSTDIR\*.pak"
    Delete "$INSTDIR\*.dll"
    Delete "$INSTDIR\*.bin"
    Delete "$INSTDIR\*.dat"
  ${EndIf}

  ; Cache do atualizador (o que estiver em uso fica).
  RMDir /r "${PIM_LOCAL}\pokeidle-manager-updater"
  ClearErrors
!macroend

; Fecha o app e o motor dele. Sem encerrar a árvore de processos: ao atualizar, este instalador é filho do app.
!macro pimStopApp
  Push $0
  nsExec::Exec `"$CmdPath" /C taskkill /F /IM "PokeIdle Manager.exe" /FI "USERNAME eq %USERNAME%"`
  Pop $0
  nsExec::Exec `"$CmdPath" /C taskkill /F /IM "PokeIdleBackend.exe" /FI "USERNAME eq %USERNAME%"`
  Pop $0
  nsExec::Exec `"$CmdPath" /C taskkill /F /IM "PokeIdleManager.exe" /FI "USERNAME eq %USERNAME%"`
  Pop $0
  ; qualquer outra coisa rodando de dentro da pasta de instalação
  nsExec::Exec `"$PowerShellPath" -NoProfile -NonInteractive -C "Get-CimInstance Win32_Process | ? { $$_.Path -and $$_.Path.StartsWith('$INSTDIR\', 'CurrentCultureIgnoreCase') } | % { Stop-Process -Id $$_.ProcessId -Force }"`
  Pop $0
  Sleep 800
  Pop $0
!macroend

; Entra no lugar da checagem padrão do electron-builder, logo antes de gravar os arquivos.
!macro customCheckAppRunning
  !insertmacro pimStopApp
  !ifndef BUILD_UNINSTALLER
    ; a versão anterior também deixava uma entrada de inicialização e um registro de desinstalação
    ReadRegStr $R9 HKCU "Software\Microsoft\Windows\CurrentVersion\Run" "PokeIdleManager"
    ${If} $R9 == '"$LOCALAPPDATA\Programs\PokeIdleManager\PokeIdleManager.exe"'
      DeleteRegValue HKCU "Software\Microsoft\Windows\CurrentVersion\Run" "PokeIdleManager"
    ${EndIf}
    DeleteRegKey HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\{3AAF4B40-C46B-4D96-A6C8-B9E7AF00517E}_is1"
    !insertmacro pimClean
  !endif
!macroend

; Um atalho só, sempre apontando para o executável novo (também numa atualização, depois da limpeza).
!macro customInstall
  ${IfNot} ${FileExists} "$newDesktopLink"
    CreateShortCut "$newDesktopLink" "$appExe" "" "$appExe" 0 "" "" "${APP_DESCRIPTION}"
    WinShell::SetLnkAUMI "$newDesktopLink" "${APP_ID}"
  ${EndIf}
  ${IfNot} ${FileExists} "$newStartMenuLink"
    CreateShortCut "$newStartMenuLink" "$appExe" "" "$appExe" 0 "" "" "${APP_DESCRIPTION}"
    WinShell::SetLnkAUMI "$newStartMenuLink" "${APP_ID}"
  ${EndIf}
  ClearErrors
!macroend
