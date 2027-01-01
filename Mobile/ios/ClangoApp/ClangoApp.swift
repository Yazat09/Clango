import SwiftUI

@main
struct ClangoApp: App {
    init() {
        ClangoNameEngine.shared.ensureLoaded()
    }

    var body: some Scene {
        WindowGroup {
            MobileBridgeView()
                .ignoresSafeArea()
        }
    }
}
