import axios from "axios"
import { serverUrl } from "../App"
import { setUserData } from "../redux/userSlice"

export const getCurrentUser = async (dispatch) => {
    try {
        const result = await axios.get(serverUrl + "/api/user/currentuser" , {withCredentials:true})
        
        dispatch(setUserData(result.data))
    } catch (error) {
        if (error.response?.status !== 401) {
            console.log(error)
        }
    }
}

export const searchPyqs = async (payload) => {
    const result = await axios.post(
        serverUrl + "/api/pyqs/search",
        payload,
        { withCredentials: true }
    )
    return result.data
}

export const loadMorePyqs = async (payload) => {
    const result = await axios.post(
        serverUrl + "/api/pyqs/more",
        payload,
        { withCredentials: true }
    )
    return result.data
}

export const downloadPdf = async (result) => {
    try {
        const response = await axios.post(serverUrl+ "/api/pdf/generate-pdf" , {result} , {
            responseType:"blob" , withCredentials:true
        })

        const blob = new Blob([response.data], {
      type: "application/pdf"
    });

    const url = window.URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = "ExamBuddy.pdf";
    link.click();

    window.URL.revokeObjectURL(url);
    } catch {
         throw new Error("PDF download failed");

    }
}
