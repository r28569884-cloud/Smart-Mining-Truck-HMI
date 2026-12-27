package com.chongqing.carinfo.mine;

/** Data source contract shared by the mock and the member-2 HTTP service. */
public interface MineRepository {

    /**
     * Read one combined snapshot. In HTTP mode this means /api/hmi/latest plus
     * /api/mine/state; telemetry and scene state remain distinguishable.
     */
    void fetchState(String vehicleId, StateCallback callback);

    void requestLight(String vehicleId, String target, String requestId, CommandCallback callback);

    /**
     * Send SmartCockpit enGin/ACon/Temp/Fen. The member-2 service waits for a
     * later readback and returns a definitive status; Cloud mode must not call it.
     */
    void sendControl(String vehicleId, String commandName, String target, String requestId,
                     ControlCallback callback);

    interface ControlCallback {
        void onConfirmed(String requestId, String commandName, String target, String observed);

        void onRejected(String reason);

        void onTimedOut(String reason);

        void onError(String code, String message);
    }

    interface StateCallback {
        void onState(MineState state);
        void onError(String code, String message);
    }

    interface CommandCallback {
        /**
         * The command was accepted for execution. This is not a confirmation of
         * lampSt: the activity still waits for a later /api/hmi/latest report.
         */
        void onAccepted(String requestId);

        /** The server rejected this request or the vehicle/device refused it. */
        void onRejected(String reason);

        /**
         * The member-2 server explicitly reported readback_timeout / cloud_timeout.
         * This is still not a lamp confirmation; the activity keeps the last
         * confirmed lamp and offers retry with the same requestId.
         */
        void onTimedOut(String reason);

        void onError(String code, String message);
    }
}
