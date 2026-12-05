import QtQuick

AnimatedImage {
    id: radar
    // Override gifUrl if this component moves out of the project.
    property url gifUrl: Qt.resolvedUrl("../output/live/radar.gif")
    source: gifUrl
    cache: false
    fillMode: Image.PreserveAspectFit
    playing: visible
    Timer {
        interval: 120000
        repeat: true
        running: radar.visible
        onTriggered: radar.source = radar.gifUrl + "?v=" + Date.now()
    }
}
